#ifndef __NATIVE_ENCODER_H__
#define __NATIVE_ENCODER_H__

#include <cstdint>
#include <map>
#include <vector>

class ADG;
class ADGNode;

struct CfgData {
    int len;
    std::vector<uint32_t> data;
    CfgData() : len(0) {}
    explicit CfgData(int len_) : len(len_) {}
    CfgData(int len_, uint32_t data_) : len(len_) { data.push_back(data_); }
};

struct CfgDataPacket {
    unsigned addr;
    std::vector<uint32_t> data;
    explicit CfgDataPacket(unsigned addr_) : addr(addr_) {}
    CfgDataPacket(unsigned addr_, uint32_t data_) : addr(addr_) { data.push_back(data_); }
};

struct NativeFieldClaim {
    int configId;
    int lane;
    int64_t value;
    NativeFieldClaim(int configId_, int64_t value_, int lane_ = -1)
        : configId(configId_), lane(lane_), value(value_) {}
};

class NativeEncoder {
public:
    static std::map<int, CfgData> encodeFields(
        ADGNode* node, const std::vector<NativeFieldClaim>& claims);
    static void packNode(
        ADG* adg, ADGNode* node, const std::map<int, CfgData>& fields,
        std::vector<CfgDataPacket>& packets);
    static void encodeNode(
        ADG* adg, ADGNode* node, const std::vector<NativeFieldClaim>& claims,
        std::vector<CfgDataPacket>& packets);
};

#endif
