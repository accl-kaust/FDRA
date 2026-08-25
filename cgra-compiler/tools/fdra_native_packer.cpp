#include <array>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "ir/adg_ir.h"
#include "mapper/native_encoder.h"
#include "nlohmann/json.hpp"

using json = nlohmann::json;

namespace {

uint32_t rotateRight(uint32_t value, unsigned count) {
    return (value >> count) | (value << (32 - count));
}

std::string sha256(const std::string& input) {
    static const uint32_t constants[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
        0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
        0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
        0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
        0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
        0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
        0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
        0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    };
    std::vector<uint8_t> message(input.begin(), input.end());
    uint64_t bitLength = static_cast<uint64_t>(message.size()) * 8;
    message.push_back(0x80);
    while ((message.size() % 64) != 56) {
        message.push_back(0);
    }
    for (int shift = 56; shift >= 0; shift -= 8) {
        message.push_back(static_cast<uint8_t>(bitLength >> shift));
    }
    uint32_t hash[8] = {
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    };
    for (size_t offset = 0; offset < message.size(); offset += 64) {
        uint32_t words[64];
        for (int index = 0; index < 16; ++index) {
            size_t base = offset + index * 4;
            words[index] = (uint32_t(message[base]) << 24)
                | (uint32_t(message[base + 1]) << 16)
                | (uint32_t(message[base + 2]) << 8)
                | uint32_t(message[base + 3]);
        }
        for (int index = 16; index < 64; ++index) {
            uint32_t first = rotateRight(words[index - 15], 7)
                ^ rotateRight(words[index - 15], 18) ^ (words[index - 15] >> 3);
            uint32_t second = rotateRight(words[index - 2], 17)
                ^ rotateRight(words[index - 2], 19) ^ (words[index - 2] >> 10);
            words[index] = words[index - 16] + first + words[index - 7] + second;
        }
        uint32_t a = hash[0], b = hash[1], c = hash[2], d = hash[3];
        uint32_t e = hash[4], f = hash[5], g = hash[6], h = hash[7];
        for (int index = 0; index < 64; ++index) {
            uint32_t sum1 = rotateRight(e, 6) ^ rotateRight(e, 11) ^ rotateRight(e, 25);
            uint32_t choice = (e & f) ^ ((~e) & g);
            uint32_t temporary1 = h + sum1 + choice + constants[index] + words[index];
            uint32_t sum0 = rotateRight(a, 2) ^ rotateRight(a, 13) ^ rotateRight(a, 22);
            uint32_t majority = (a & b) ^ (a & c) ^ (b & c);
            uint32_t temporary2 = sum0 + majority;
            h = g; g = f; f = e; e = d + temporary1;
            d = c; c = b; b = a; a = temporary1 + temporary2;
        }
        hash[0] += a; hash[1] += b; hash[2] += c; hash[3] += d;
        hash[4] += e; hash[5] += f; hash[6] += g; hash[7] += h;
    }
    std::ostringstream result;
    result << std::hex << std::setfill('0');
    for (uint32_t word : hash) {
        result << std::setw(8) << word;
    }
    return result.str();
}

std::string readFile(const std::string& path) {
    std::ifstream stream(path.c_str(), std::ios::binary);
    if (!stream) {
        throw std::runtime_error("cannot open " + path);
    }
    std::ostringstream contents;
    contents << stream.rdbuf();
    return contents.str();
}

int64_t decimal(const std::string& value, const std::string& where) {
    if (value.empty()) {
        throw std::runtime_error(where + " must be a decimal string");
    }
    size_t index = value[0] == '-' ? 1 : 0;
    if (index == value.size()) {
        throw std::runtime_error(where + " must be a decimal string");
    }
    for (size_t position = index; position < value.size(); ++position) {
        if (value[position] < '0' || value[position] > '9') {
            throw std::runtime_error(where + " must be a decimal string");
        }
    }
    try {
        size_t parsed = 0;
        int64_t result = std::stoll(value, &parsed, 10);
        if (parsed != value.size()) {
            throw std::runtime_error(where + " must be a decimal string");
        }
        return result;
    } catch (const std::out_of_range&) {
        throw std::runtime_error(where + " exceeds the native signed 64-bit boundary");
    }
}

void exactKeys(const json& value, const std::vector<std::string>& required, const std::string& where) {
    if (!value.is_object() || value.size() != required.size()) {
        throw std::runtime_error(where + " has unsupported or missing fields");
    }
    for (const std::string& key : required) {
        if (!value.count(key)) {
            throw std::runtime_error(where + " has unsupported or missing fields");
        }
    }
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "usage: fdra-native-packer <cgra_adg.json> <fields.json> <program.json>\n";
        return 2;
    }
    try {
        std::string adgBytes = readFile(argv[1]);
        std::string requestBytes = readFile(argv[2]);
        json request = json::parse(requestBytes);
        exactKeys(request, {
            "schema", "fabric", "adg_sha256", "claims", "host_calls", "iob_enable_mask",
        }, "native request");
        if (request["schema"] != "fdra-native-fields/1") {
            throw std::runtime_error("unsupported native request schema");
        }
        if (!request["fabric"].is_string() || !request["adg_sha256"].is_string()
                || !request["claims"].is_array() || !request["host_calls"].is_array()
                || !request["iob_enable_mask"].is_string()) {
            throw std::runtime_error("native request fields have invalid types");
        }
        std::string actualHash = sha256(adgBytes);
        if (request["adg_sha256"].get<std::string>() != actualHash) {
            throw std::runtime_error("native request ADG fingerprint does not match cgra_adg.json");
        }

        ADGIR adgIr(argv[1]);
        ADG* adg = adgIr.getADG();
        std::map<int, std::vector<NativeFieldClaim> > claims;
        size_t claimIndex = 0;
        for (const json& raw : request["claims"]) {
            std::string where = "claims[" + std::to_string(claimIndex++) + "]";
            if (!raw.is_object()) {
                throw std::runtime_error(where + " must be an object");
            }
            bool hasLane = raw.count("lane") != 0;
            exactKeys(raw,
                hasLane ? std::vector<std::string>{"instance", "config_id", "value", "lane"}
                        : std::vector<std::string>{"instance", "config_id", "value"}, where);
            if (!raw["instance"].is_number_integer() || !raw["config_id"].is_number_integer()
                    || !raw["value"].is_string()
                    || (hasLane && !raw["lane"].is_number_integer())) {
                throw std::runtime_error(where + " has invalid field types");
            }
            int instance = raw["instance"].get<int>();
            int configId = raw["config_id"].get<int>();
            int lane = hasLane ? raw["lane"].get<int>() : -1;
            if (instance < 0 || configId < 0 || lane < -1) {
                throw std::runtime_error(where + " IDs must be nonnegative");
            }
            if (adg->nodes().count(instance) == 0) {
                throw std::runtime_error(where + " names unknown ADG instance " + std::to_string(instance));
            }
            claims[instance].push_back(NativeFieldClaim(
                configId, decimal(raw["value"].get<std::string>(), where + ".value"), lane));
        }

        std::vector<CfgDataPacket> packets;
        for (const auto& entry : claims) {
            NativeEncoder::encodeNode(adg, adg->node(entry.first), entry.second, packets);
        }
        json packetJson = json::array();
        for (const CfgDataPacket& packet : packets) {
            packetJson.push_back({{"address", packet.addr}, {"data", packet.data}});
        }
        json preCalls = json::array();
        json postCalls = json::array();
        size_t hostIndex = 0;
        for (const json& call : request["host_calls"]) {
            std::string where = "host_calls[" + std::to_string(hostIndex++) + "]";
            exactKeys(call, {
                "node", "kind", "buffer", "buffer_offset_bytes", "spad_address_bytes",
                "size_bytes", "iob", "bank",
            }, where);
            if (!call["node"].is_string() || call["node"].get<std::string>().empty()
                    || !call["kind"].is_string() || call["buffer"].is_null()
                    || !call["buffer_offset_bytes"].is_number_integer()
                    || !call["spad_address_bytes"].is_number_integer()
                    || !call["size_bytes"].is_number_integer()
                    || !call["iob"].is_number_integer() || !call["bank"].is_number_integer()) {
                throw std::runtime_error(where + " has invalid field types");
            }
            std::string kind = call["kind"].get<std::string>();
            if (kind == "load_data") {
                preCalls.push_back(call);
            } else if (kind == "store_data") {
                postCalls.push_back(call);
            } else {
                throw std::runtime_error(where + " has unsupported kind " + kind);
            }
        }
        json hostCalls = json::array();
        hostCalls.push_back({
            {"kind", "load_config"}, {"configuration_packet_count", packets.size()},
        });
        for (const json& call : preCalls) {
            hostCalls.push_back(call);
        }
        hostCalls.push_back({
            {"kind", "config"}, {"configuration_packet_count", packets.size()},
        });
        hostCalls.push_back({
            {"kind", "execute"}, {"iob_enable_mask", request["iob_enable_mask"]},
        });
        for (const json& call : postCalls) {
            hostCalls.push_back(call);
        }
        json output = {
            {"schema", "fdra-native-program/1"},
            {"fabric", request["fabric"]},
            {"adg_sha256", actualHash},
            {"packets", packetJson},
            {"host_calls", hostCalls},
            {"iob_enable_mask", request["iob_enable_mask"]},
        };
        std::ofstream stream(argv[3]);
        if (!stream) {
            throw std::runtime_error(std::string("cannot open output ") + argv[3]);
        }
        stream << std::setw(2) << output << '\n';
    } catch (const std::exception& error) {
        std::cerr << "fdra-native-packer: " << error.what() << std::endl;
        return 1;
    }
    return 0;
}
