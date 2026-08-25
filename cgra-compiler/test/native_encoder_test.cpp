#include <functional>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "adg/adg.h"
#include "adg/adg_node.h"
#include "mapper/native_encoder.h"

namespace {

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void expectFailure(const std::function<void()>& action, const char* message) {
    try {
        action();
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::runtime_error(message);
}

}  // namespace

int main() {
    try {
        ADG adg;
        adg.setCfgDataWidth(32);
        adg.setCfgBlkOffset(2);
        GPENode* node = new GPENode(9);
        node->setCfgBlkIdx(3);
        node->setNumOperands(2);
        node->addConfigInfo(1, CfgDataLoc{0, 3});
        node->addConfigInfo(2, CfgDataLoc{4, 7});
        node->addConfigInfo(3, CfgDataLoc{2, 5});
        adg.addNode(9, node);

        expectFailure([&]() {
            NativeEncoder::encodeFields(node, {
                NativeFieldClaim(1, 2), NativeFieldClaim(1, 3),
            });
        }, "conflicting writes to one field were accepted");

        expectFailure([&]() {
            NativeEncoder::encodeFields(node, {
                NativeFieldClaim(1, 2), NativeFieldClaim(3, 1),
            });
        }, "overlapping native fields were accepted");

        std::map<int, CfgData> fields = NativeEncoder::encodeFields(node, {
            NativeFieldClaim(1, 5),
            NativeFieldClaim(2, 2, 0), NativeFieldClaim(2, 3, 1),
        });
        require(fields.size() == 2, "valid fields were not retained");
        require(fields.at(0).data.at(0) == 5, "full field value changed");
        require(fields.at(4).data.at(0) == 14, "RDU lane values packed incorrectly");

        std::vector<CfgDataPacket> packets;
        NativeEncoder::packNode(&adg, node, fields, packets);
        require(packets.size() == 1, "one config word produced multiple packets");
        require(packets[0].addr == 12, "configuration block address changed");
        require(packets[0].data.size() == 1, "configuration packet width changed");
        require(packets[0].data[0] == 0xe5, "configuration bits changed");
    } catch (const std::exception& error) {
        std::cerr << error.what() << std::endl;
        return 1;
    }
    return 0;
}
