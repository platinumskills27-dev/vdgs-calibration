// Offline Fleet30 OT128 validation. Reuses the project's pilot decoder and Hesai SDK 2.0.
#include "udp1_4_parser.h"
#include <cassert>
#include <fstream>
#include <vector>
#include <algorithm>
#include <cmath>
#include <cstring>
using namespace hesai::lidar;
using Pt=LidarPointXYZI;
unsigned get(const unsigned char*b){unsigned v;memcpy(&v,b,4);return v;}
static unsigned table[256];
void crc(const unsigned char*p,int n){
 unsigned v=~0u;while(n--)v=(v<<8)^table[(v>>24)^*p++];assert(v==get(p));
}
static constexpr int rays=900*256;
unsigned unit(const unsigned char*b,int i){
 int l=72+(i/128)*386+3*(i%128);
 return b[l]+256*b[l+1];
}
struct P {float x,y,z; unsigned short ray; unsigned char power,changed;};
static_assert(sizeof(P)==16);
int main(int argc,char**argv){
 assert(argc==2);
 for(unsigned i=0;i<256;i++){
  unsigned v=i<<24;for(int j=0;j<8;j++)v=(v<<1)^((v>>31)*0x04c11db7u);
  table[i]=v;
 }
 std::ifstream in("OT128.pcap",std::ios::binary);
 in.seekg(0,std::ios::end);assert(in.tellg()==712800024);
 in.seekg(0);unsigned char b[880];assert(in.read((char*)b,24));
 assert(get(b)==0xa1b2c3d4 && get(b+20)==1);
 // Time-varying foreground colour only. Never use it to estimate the pose.
 std::vector<unsigned> far(rays),missing(rays);
 for(int k=0;k<900;k+=45){
  in.seekg(24+880*900*k);
  for(int j=0;j<900;j++){
   assert(in.read((char*)b,880));
   for(int i=0;i<256;i++){
    unsigned d=unit(b,i);int n=j*256+i;
    if(!d)missing[n]++;else far[n]=std::max(far[n],d);
   }
  }
 }
 in.seekg(24);
 static Udp1_4Parser<Pt> sdk("OT128");
 sdk.LoadCorrectionFile("angles.csv");sdk.LoadFiretimesFile("fire.csv");
 assert(sdk.isSetCorrectionSucc() && sdk.isSetFiretimeSucc());
 LidarDecodedFrame<Pt> f(902,256);f.fParam.rotation_flag=10240;f.fParam.firetimes_flag=true;f.fParam.distance_correction_flag=false;
 std::ofstream out(argv[1],std::ios::binary);
 std::vector<P> frame;frame.reserve(rays);
 long total=0,num_foreground=0;
 for(int k=0;k<900;k++){
  frame.clear();unsigned valid=0;
  for(int j=0;j<900;j++){
   assert(in.read((char*)b,880));assert(get(b+8)==864&&get(b+12)==864&&get(b+58)==0x0401ffee);
   assert(get(b+4)==unsigned(k%10*100000+(j*100000+50000)/900));
   assert(get(b)==1797897600u+k/10);
   assert(get(b+872)==unsigned(k*900+j));crc(b+70,772);crc(b+846,30);
   assert(b[70]+256*b[71]==j*40 && b[456]+256*b[457]==j*40+20);
   unsigned sum=0;for(int m=30;m<50;m+=2)sum+=b[m]*256+b[m+1];
   while(sum>65535)sum=(sum&65535)+(sum>>16);assert(sum==65535);
   UdpPacket packet(b+58,822);
   assert(!sdk.DecodePacket(f,packet,j));
   if(f.scan_complete){assert(j==0);assert(!sdk.DecodePacket(f,packet,j));}
   assert(!sdk.ComputeXYZI(f,j));assert(f.valid_points[j]==256);
   for(int i=0;i<256;i++){
    int n=j*256+i;
    auto &p=f.points[n];float d=sqrtf(p.x*p.x+p.y*p.y+p.z*p.z);
    unsigned r=unit(b,i);
    assert(fabs(d-.004*r)<.0002);
    if(!r)continue;
    valid++;
    bool changed=r+100<far[n] || missing[n]>=4;
    num_foreground+=changed;
    // Save all changing rays and a uniform deterministic sample of static context.
    // All raw packets, channels and ranges above have been decoded and checked.
    if(!changed && (n*2654435769u >> 27)>1)continue;
    frame.push_back({p.x,p.y,p.z,(unsigned short)(n/128),(unsigned char)p.intensity,(unsigned char)changed});
   }
  }
  double end=f.frame_end_timestamp;
  assert(std::abs(end-(1797897600.+.1*k+.099944))<.00001);
  unsigned count=frame.size();
  out.write((char*)&end,8);out.write((char*)&valid,4);out.write((char*)&count,4);
  out.write((char*)frame.data(),count*sizeof(P));assert(out.good());
  total+=valid;f.packet_num=0;
 }
 out.close();assert(out.good());
 printf("frames 900 packets 810000 points %ld foreground %ld\n",total,num_foreground);
}
