#include "mapper/native_encoder.h"
#include <algorithm>

#include <limits>
#include <set>
#include <string>
#include <sstream>
#include <stdexcept>

#include "adg/adg.h"
#include "adg/adg_node.h"

namespace {

uint64_t encodedValue(int64_t value, int width, const std::string& where) {
    if (width <= 0 || width > 64) {
        throw std::runtime_error(where + " has unsupported width " + std::to_string(width));
    }
    if (value < 0) {
        int64_t minimum = width == 64
            ? std::numeric_limits<int64_t>::min()
            : -(int64_t(1) << (width - 1));
        if (value < minimum) {
            throw std::runtime_error(where + " signed value does not fit its native field");
        }
    } else if (width < 63) {
        uint64_t maximum = (uint64_t(1) << width) - 1;
        if (static_cast<uint64_t>(value) > maximum) {
            throw std::runtime_error(where + " unsigned value does not fit its native field");
        }
    }
    uint64_t bits = static_cast<uint64_t>(value);
    if (width < 64) {
        bits &= (uint64_t(1) << width) - 1;
    }
    return bits;
}

CfgData fieldData(int64_t value, int width, const std::string& where) {
    uint64_t bits = encodedValue(value, width, where);
    CfgData result(width);
    int remaining = width;
    while (remaining > 0) {
        result.data.push_back(static_cast<uint32_t>(bits & 0xffffffffu));
        bits >>= 32;
        remaining -= 32;
    }
    return result;
}

std::string fieldName(ADGNode* node, int configId) {
    return "ADG " + std::to_string(node->id()) + " config " + std::to_string(configId);
}

}  // namespace

std::map<int, CfgData> NativeEncoder::encodeFields(
    ADGNode* node, const std::vector<NativeFieldClaim>& claims) {
    if (node == nullptr) {
        throw std::runtime_error("native field encoder received a null ADG node");
    }
    std::map<int, std::vector<NativeFieldClaim> > grouped;
    for (const NativeFieldClaim& claim : claims) {
        if (!node->configInfo().count(claim.configId)) {
            throw std::runtime_error(fieldName(node, claim.configId) + " is unknown");
        }
        grouped[claim.configId].push_back(claim);
    }

    std::map<int, CfgData> result;
    std::vector<std::pair<int, int> > occupied;
    for (const auto& entry : grouped) {
        int configId = entry.first;
        const CfgDataLoc& location = node->configInfo(configId);
        int width = location.high - location.low + 1;
        if (width <= 0 || width > 64) {
            throw std::runtime_error(
                fieldName(node, configId) + " has unsupported width " + std::to_string(width));
        }
        bool hasFull = false;
        int64_t fullValue = 0;
        std::map<int, int64_t> lanes;
        for (const NativeFieldClaim& claim : entry.second) {
            if (claim.lane < 0) {
                if (!lanes.empty()) {
                    throw std::runtime_error(fieldName(node, configId) + " mixes full and lane claims");
                }
                if (hasFull && fullValue != claim.value) {
                    throw std::runtime_error(fieldName(node, configId) + " has conflicting values");
                }
                hasFull = true;
                fullValue = claim.value;
            } else {
                if (hasFull) {
                    throw std::runtime_error(fieldName(node, configId) + " mixes full and lane claims");
                }
                auto previous = lanes.find(claim.lane);
                if (previous != lanes.end() && previous->second != claim.value) {
                    throw std::runtime_error(fieldName(node, configId) + " has conflicting lane values");
                }
                lanes[claim.lane] = claim.value;
            }
        }

        CfgData data;
        if (hasFull) {
            data = fieldData(fullValue, width, fieldName(node, configId));
        } else {
            FUNode* fu = dynamic_cast<FUNode*>(node);
            if (fu == nullptr || fu->numOperands() <= 0 || width % fu->numOperands() != 0) {
                throw std::runtime_error(fieldName(node, configId) + " cannot be lane encoded");
            }
            int laneWidth = width / fu->numOperands();
            uint64_t aggregate = 0;
            for (const auto& lane : lanes) {
                if (lane.first < 0 || lane.first >= fu->numOperands()) {
                    throw std::runtime_error(fieldName(node, configId) + " lane is out of range");
                }
                uint64_t value = encodedValue(
                    lane.second, laneWidth,
                    fieldName(node, configId) + " lane " + std::to_string(lane.first));
                aggregate |= value << (laneWidth * lane.first);
            }
            data = fieldData(static_cast<int64_t>(aggregate), width, fieldName(node, configId));
        }

        for (const auto& range : occupied) {
            if (location.low <= range.second && range.first <= location.high) {
                throw std::runtime_error(fieldName(node, configId) + " overlaps another claimed field");
            }
        }
        occupied.push_back(std::make_pair(location.low, location.high));
        result[location.low] = data;
    }
    return result;
}

void NativeEncoder::packNode(
    ADG* adg, ADGNode* node, const std::map<int, CfgData>& fields,
    std::vector<CfgDataPacket>& packets) {
    if (adg == nullptr || node == nullptr) {
        throw std::runtime_error("native packet encoder received a null ADG or node");
    }
    if (fields.empty()) {
        return;
    }
    int cfgWidth = adg->cfgDataWidth();
    if (cfgWidth <= 0 || (cfgWidth >= 32 ? cfgWidth % 32 != 0 : 32 % cfgWidth != 0)) {
        throw std::runtime_error("native cfg_data_width must divide or be divisible by 32");
    }
    int totalBits = 0;
    std::set<unsigned> addresses;
    for (const auto& entry : fields) {
        if (entry.first < 0 || entry.second.len <= 0) {
            throw std::runtime_error("native field location and width must be positive");
        }
        totalBits = std::max(totalBits, entry.first + entry.second.len);
        unsigned first = static_cast<unsigned>(entry.first / cfgWidth);
        unsigned last = static_cast<unsigned>((entry.first + entry.second.len - 1) / cfgWidth);
        for (unsigned address = first; address <= last; ++address) {
            addresses.insert(address);
        }
    }
    std::vector<uint32_t> words((totalBits + 31) / 32, 0);
    for (const auto& entry : fields) {
        int low = entry.first;
        const CfgData& field = entry.second;
        if (static_cast<int>(field.data.size()) < (field.len + 31) / 32) {
            throw std::runtime_error("native field data is shorter than its declared width");
        }
        for (int bit = 0; bit < field.len; ++bit) {
            if ((field.data[bit / 32] >> (bit % 32)) & 1u) {
                int target = low + bit;
                words[target / 32] |= uint32_t(1) << (target % 32);
            }
        }
    }

    unsigned highAddress = static_cast<unsigned>(node->cfgBlkIdx() << adg->cfgBlkOffset());
    for (unsigned address : addresses) {
        CfgDataPacket packet(highAddress | address);
        if (cfgWidth >= 32) {
            int wordsPerPacket = cfgWidth / 32;
            for (int index = 0; index < wordsPerPacket; ++index) {
                size_t word = static_cast<size_t>(address) * wordsPerPacket + index;
                packet.data.push_back(word < words.size() ? words[word] : 0);
            }
        } else {
            int packetsPerWord = 32 / cfgWidth;
            uint32_t mask = (uint32_t(1) << cfgWidth) - 1;
            size_t word = address / packetsPerWord;
            int shift = (address % packetsPerWord) * cfgWidth;
            packet.data.push_back((words[word] >> shift) & mask);
        }
        packets.push_back(packet);
    }
}

void NativeEncoder::encodeNode(
    ADG* adg, ADGNode* node, const std::vector<NativeFieldClaim>& claims,
    std::vector<CfgDataPacket>& packets) {
    packNode(adg, node, encodeFields(node, claims), packets);
}
