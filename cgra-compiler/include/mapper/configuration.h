#ifndef __CONFIGURATION_H__
#define __CONFIGURATION_H__

#include "mapper/mapping.h"
#include "mapper/native_encoder.h"



// CGRA Configuration
class Configuration
{
private:
    Mapping* _mapping;
    std::map<int, int> _dfgIoSpadAddrs; // base address in spad for each DFG IO, <id, addr>
public:
    Configuration(Mapping* mapping) : _mapping(mapping) {}
    ~Configuration(){}
    const std::map<int, int>& dfgIoSpadAddrs(){ return _dfgIoSpadAddrs; }
    void setDfgIoSpadAddr(int id, int addr){ _dfgIoSpadAddrs[id] = addr; }
    // get config data for GPE, return<LSB-location, CfgData>
    std::map<int, CfgData> getGpeCfgData(GPENode* node);
    // get config data for GIB, return<LSB-location, CfgData>
    std::map<int, CfgData> getGibCfgData(GIBNode* node);
    // get config data for IOB, return<LSB-location, CfgData>
    std::map<int, CfgData> getIobCfgData(IOBNode* node);
    // get config data for ADG node
    void getNodeCfgData(ADGNode* node, std::vector<CfgDataPacket>& cfg);
    // get config data for ADG
    void getCfgData(std::vector<CfgDataPacket>& cfg);
    // dump config data
    void dumpCfgData(std::ostream& os);
};






#endif