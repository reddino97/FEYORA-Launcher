#define DISCORDPP_IMPLEMENTATION
#include "discordpp.h"

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>

#if defined(_WIN32)
#define FEYORA_EXPORT extern "C" __declspec(dllexport)
#else
#define FEYORA_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {
// Riceve il token con cui ricollegarsi senza chiedere di nuovo l'accesso; vuoto = non vale piu'.
using TokenHandler = void (*)(const char*);

std::recursive_mutex g_mutex;
std::shared_ptr<discordpp::Client> g_client;
std::thread g_callback_thread;
std::atomic<bool> g_running{false};
std::string g_status = "not_started";
std::string g_error;
bool g_authorization_started = false;
unsigned g_attempt = 0;     // le risposte dei tentativi annullati si ignorano
TokenHandler g_token_handler = nullptr;
std::string g_refresh_token;

std::string escape_json(const std::string& value) {
    std::string escaped;
    escaped.reserve(value.size() + 8);
    for (unsigned char ch : value) {
        switch (ch) {
        case '"': escaped += "\\\""; break;
        case '\\': escaped += "\\\\"; break;
        case '\b': escaped += "\\b"; break;
        case '\f': escaped += "\\f"; break;
        case '\n': escaped += "\\n"; break;
        case '\r': escaped += "\\r"; break;
        case '\t': escaped += "\\t"; break;
        default:
            if (ch < 0x20) {
                static const char hex[] = "0123456789abcdef";
                escaped += "\\u00";
                escaped += hex[(ch >> 4) & 0x0f];
                escaped += hex[ch & 0x0f];
            } else {
                escaped += static_cast<char>(ch);
            }
        }
    }
    return escaped;
}

size_t copy_result(const std::string& json, char* output, size_t capacity) {
    const size_t required = json.size() + 1;
    if (output && capacity) {
        const size_t count = (required <= capacity) ? json.size() : capacity - 1;
        std::memcpy(output, json.data(), count);
        output[count] = '\0';
    }
    return required;
}

void fail(const char* status, const std::string& error) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    g_error = error;
    g_status = status;
    g_authorization_started = false;
}

void remember(const std::string& refresh_token) {
    g_refresh_token = refresh_token;
    if (g_token_handler) g_token_handler(refresh_token.c_str());
}

void refresh(std::shared_ptr<discordpp::Client> client, uint64_t application_id);

// Risposta comune al primo accesso e al rinnovo: Discord cambia ogni volta entrambi i token.
auto use_token(std::shared_ptr<discordpp::Client> client, bool renewing) {
    return [client, renewing](discordpp::ClientResult result, std::string access_token,
                              std::string refresh_token,
                              discordpp::AuthorizationTokenType token_type, int32_t, std::string) {
        std::lock_guard<std::recursive_mutex> lock(g_mutex);
        if (!result.Successful()) {
            // Senza rete il token resta buono; con un rifiuto di Discord serve un nuovo accesso.
            const int code = static_cast<int>(result.Status());
            const bool refused = renewing && (code == 400 || code == 401);
            if (refused) remember("");
            fail(refused ? "signed_out" : "token_error", refused ? "" : result.Error());
            return;
        }
        remember(refresh_token);
        client->UpdateToken(token_type, access_token, [client](discordpp::ClientResult update) {
            std::lock_guard<std::recursive_mutex> update_lock(g_mutex);
            if (!update.Successful()) {
                fail("token_error", update.Error());
                return;
            }
            g_error.clear();
            g_authorization_started = false;
            if (client->GetStatus() == discordpp::Client::Status::Disconnected) client->Connect();
        });
    };
}

void refresh(std::shared_ptr<discordpp::Client> client, uint64_t application_id) {
    client->RefreshToken(application_id, g_refresh_token, use_token(client, true));
}
}

FEYORA_EXPORT void FeyoraDiscordSetTokenHandler(TokenHandler handler) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    g_token_handler = handler;
}

FEYORA_EXPORT int FeyoraDiscordStart(uint64_t application_id) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (g_client) return 1;
    if (application_id == 0) {
        g_error = "Application ID non configurato";
        g_status = "error";
        return 0;
    }

    try {
        g_client = std::make_shared<discordpp::Client>();
        g_client->SetApplicationId(application_id);
        g_error.clear();
        g_status = "starting";
        g_authorization_started = false;
        g_client->SetStatusChangedCallback([](discordpp::Client::Status status,
                                               discordpp::Client::Error error,
                                               int32_t error_detail) {
            std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
            g_status = discordpp::Client::StatusToString(status);
            if (error != discordpp::Client::Error::None) {
                g_error = std::string(discordpp::Client::ErrorToString(error)) +
                          " (" + std::to_string(error_detail) + ")";
            }
        });
        g_client->SetTokenExpirationCallback([application_id] {
            std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
            if (g_client && !g_refresh_token.empty()) refresh(g_client, application_id);
        });
        g_running = true;
        g_callback_thread = std::thread([] {
            while (g_running.load()) {
                {
                    std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
                    if (g_client) discordpp::RunCallbacks();
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(16));
            }
        });
        return 1;
    } catch (const std::exception& error) {
        g_error = error.what();
        g_status = "error";
        return 0;
    } catch (...) {
        g_error = "Errore durante l'inizializzazione del Discord Social SDK";
        g_status = "error";
        return 0;
    }
}

FEYORA_EXPORT int FeyoraDiscordAuthorize(uint64_t application_id) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (!g_client || application_id == 0) return 0;
    if (g_authorization_started) {
        // L'utente ha chiuso la pagina di Discord e riprova.
        if (g_status != "authorizing") return 0;
        g_client->AbortAuthorize();
    }

    g_authorization_started = true;
    const unsigned attempt = ++g_attempt;
    auto client = g_client;
    auto verifier = client->CreateAuthorizationCodeVerifier();
    discordpp::AuthorizationArgs args{};
    args.SetClientId(application_id);
    args.SetScopes(discordpp::Client::GetDefaultPresenceScopes());
    args.SetCodeChallenge(verifier.Challenge());

    client->Authorize(args, [client, verifier, application_id, attempt](
                                auto auth_result, auto code, auto redirect_uri) {
        std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
        if (attempt != g_attempt) return;
        if (!auth_result.Successful()) {
            fail("authorization_error", auth_result.Error());
            return;
        }
        client->GetToken(application_id, code, verifier.Verifier(), redirect_uri,
                         use_token(client, false));
    });
    g_error.clear();
    g_status = "authorizing";
    return 1;
}

// Riprende l'accesso salvato, senza mostrare nulla.
FEYORA_EXPORT int FeyoraDiscordResume(uint64_t application_id, const char* refresh_token) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (!g_client || !refresh_token || !*refresh_token || g_authorization_started) return 0;
    g_authorization_started = true;
    g_refresh_token = refresh_token;
    g_error.clear();
    g_status = "resuming";
    refresh(g_client, application_id);
    return 1;
}

// Toglie a FEYORA il permesso di leggere gli amici e dimentica l'accesso.
FEYORA_EXPORT void FeyoraDiscordSignOut(uint64_t application_id) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (!g_client) return;
    ++g_attempt;
    g_client->AbortAuthorize();
    if (!g_refresh_token.empty())
        g_client->RevokeToken(application_id, g_refresh_token, [](discordpp::ClientResult) {});
    remember("");
    g_client->Disconnect();
    g_error.clear();
    g_status = "signed_out";
    g_authorization_started = false;
}

FEYORA_EXPORT size_t FeyoraDiscordGetState(char* output, size_t capacity) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    const std::string json = "{\"status\":\"" + escape_json(g_status) +
        "\",\"connected\":" + (g_status == "Ready" ? "true" : "false") +
        ",\"error\":\"" + escape_json(g_error) + "\"}";
    return copy_result(json, output, capacity);
}

FEYORA_EXPORT size_t FeyoraDiscordGetFriends(char* output, size_t capacity) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    std::string json = "[";
    bool first = true;
    if (g_client && g_status == "Ready") {
        for (auto group : {discordpp::RelationshipGroupType::OnlinePlayingGame,
                           discordpp::RelationshipGroupType::OnlineElsewhere}) {
            for (const auto& relationship : g_client->GetRelationshipsByGroup(group)) {
                if (relationship.DiscordRelationshipType() != discordpp::RelationshipType::Friend)
                    continue;
                auto user = relationship.User();
                if (!user || !*user) continue;
                const std::string name = (*user).DisplayName();
                const std::string avatar = (*user).AvatarUrl(
                    discordpp::UserHandle::AvatarType::Webp,
                    discordpp::UserHandle::AvatarType::Png);
                const auto activity = (*user).GameActivity();
                const std::string playing = !activity ? "" :
                    activity->Details().value_or(activity->Name());
                if (!first) json += ",";
                first = false;
                json += "{\"id\":\"" + std::to_string(relationship.Id()) +
                    "\",\"name\":\"" + escape_json(name) +
                    "\",\"status\":\"" + escape_json(discordpp::EnumToString((*user).Status())) +
                    "\",\"playing\":\"" + escape_json(playing) +
                    "\",\"avatar\":\"" + escape_json(avatar) + "\"}";
            }
        }
    }
    json += "]";
    return copy_result(json, output, capacity);
}

FEYORA_EXPORT void FeyoraDiscordStop() {
    g_running = false;
    if (g_callback_thread.joinable()) g_callback_thread.join();
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    g_client.reset();
    g_refresh_token.clear();
    g_status = "not_started";
    g_error.clear();
    g_authorization_started = false;
}
