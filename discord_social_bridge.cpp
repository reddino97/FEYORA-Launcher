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

namespace {
std::recursive_mutex g_mutex;
std::shared_ptr<discordpp::Client> g_client;
std::thread g_callback_thread;
std::atomic<bool> g_running{false};
std::string g_status = "not_started";
std::string g_error;
bool g_authorization_started = false;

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
}

extern "C" __declspec(dllexport) int FeyoraDiscordStart(uint64_t application_id) {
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

extern "C" __declspec(dllexport) int FeyoraDiscordAuthorize(uint64_t application_id) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (!g_client || application_id == 0 || g_authorization_started) return 0;

    g_authorization_started = true;
    auto client = g_client;
    auto verifier = client->CreateAuthorizationCodeVerifier();
    discordpp::AuthorizationArgs args{};
    args.SetClientId(application_id);
    args.SetScopes(discordpp::Client::GetDefaultPresenceScopes());
    args.SetCodeChallenge(verifier.Challenge());

    client->Authorize(args, [client, verifier, application_id](auto auth_result, auto code,
                                                                auto redirect_uri) {
        if (!auth_result.Successful()) {
            std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
            g_error = auth_result.Error();
            g_status = "authorization_error";
            g_authorization_started = false;
            return;
        }
        client->GetToken(application_id, code, verifier.Verifier(), redirect_uri,
            [client](auto token_result, std::string access_token, std::string,
                     discordpp::AuthorizationTokenType token_type, int32_t, std::string) {
                if (!token_result.Successful()) {
                    std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
                    g_error = token_result.Error();
                    g_status = "token_error";
                    g_authorization_started = false;
                    return;
                }
                client->UpdateToken(token_type, access_token, [client](auto update_result) {
                    std::lock_guard<std::recursive_mutex> callback_lock(g_mutex);
                    if (!update_result.Successful()) {
                        g_error = update_result.Error();
                        g_status = "token_error";
                        g_authorization_started = false;
                        return;
                    }
                    g_error.clear();
                    client->Connect();
                });
            });
    });
    g_status = "authorizing";
    return 1;
}

extern "C" __declspec(dllexport) size_t FeyoraDiscordGetState(char* output, size_t capacity) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    const std::string json = "{\"status\":\"" + escape_json(g_status) +
        "\",\"connected\":" + (g_status == "Ready" ? "true" : "false") +
        ",\"error\":\"" + escape_json(g_error) + "\"}";
    return copy_result(json, output, capacity);
}

extern "C" __declspec(dllexport) size_t FeyoraDiscordGetFriends(char* output, size_t capacity) {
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
                if (!first) json += ",";
                first = false;
                json += "{\"id\":\"" + std::to_string(relationship.Id()) +
                    "\",\"name\":\"" + escape_json(name) +
                    "\",\"status\":\"" + escape_json(discordpp::EnumToString((*user).Status())) +
                    "\",\"avatar\":\"" + escape_json(avatar) + "\"}";
            }
        }
    }
    json += "]";
    return copy_result(json, output, capacity);
}

extern "C" __declspec(dllexport) void FeyoraDiscordStop() {
    g_running = false;
    if (g_callback_thread.joinable()) g_callback_thread.join();
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    g_client.reset();
    g_status = "not_started";
    g_error.clear();
    g_authorization_started = false;
}
