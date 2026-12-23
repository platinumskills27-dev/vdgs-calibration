// Offline Fleet30 OT128 validation. Reuses the project's pilot decoder and Hesai SDK 2.0.
#include "udp1_4_parser.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <vector>
using namespace hesai::lidar;
using Pt = LidarPointXYZI;
void require(bool condition, const char *message) {
    if (!condition)
        throw std::runtime_error(message);
}

void read_exact(std::ifstream &input, unsigned char *buffer, std::streamsize size) {
    if (!input.read(reinterpret_cast<char *>(buffer), size)) {
        throw std::runtime_error("Truncated PCAP or failed read");
    }
}

unsigned get(const unsigned char *b) {
    unsigned v;
    memcpy(&v, b, 4);
    return v;
}
static unsigned table[256];
void crc(const unsigned char *p, int n) {
    unsigned v = ~0u;
    while (n--)
        v = (v << 8) ^ table[(v >> 24) ^ *p++];
    require(v == get(p), "CRC mismatch");
}
static constexpr int rays = 900 * 256;
unsigned unit(const unsigned char *b, int i) {
    int l = 72 + (i / 128) * 386 + 3 * (i % 128);
    return b[l] + 256 * b[l + 1];
}
struct P {
    float x, y, z;
    unsigned short ray;
    unsigned char power, changed;
};
static_assert(sizeof(P) == 16);
int main(int argc, char **argv) try {
    require(argc == 2, "Usage: decode OUTPUT");
    for (unsigned i = 0; i < 256; i++) {
        unsigned v = i << 24;
        for (int j = 0; j < 8; j++)
            v = (v << 1) ^ ((v >> 31) * 0x04c11db7u);
        table[i] = v;
    }
    std::ifstream in("OT128.pcap", std::ios::binary);
    require(in.is_open(), "Cannot open OT128.pcap");
    in.seekg(0, std::ios::end);
    require(in.tellg() == 712800024, "Unexpected PCAP size");
    in.seekg(0);
    unsigned char b[880];
    read_exact(in, b, 24);
    require(get(b) == 0xa1b2c3d4 && get(b + 20) == 1, "Invalid PCAP header");
    // Time-varying foreground colour only. Never use it to estimate the pose.
    std::vector<unsigned> far(rays), missing(rays);
    for (int k = 0; k < 900; k += 45) {
        in.seekg(24 + 880 * 900 * k);
        for (int j = 0; j < 900; j++) {
            read_exact(in, b, 880);
            for (int i = 0; i < 256; i++) {
                unsigned d = unit(b, i);
                int n = j * 256 + i;
                if (!d)
                    missing[n]++;
                else
                    far[n] = std::max(far[n], d);
            }
        }
    }
    in.seekg(24);
    static Udp1_4Parser<Pt> sdk("OT128");
    sdk.LoadCorrectionFile("angles.csv");
    sdk.LoadFiretimesFile("fire.csv");
    require(sdk.isSetCorrectionSucc() && sdk.isSetFiretimeSucc(),
            "Failed to load sensor corrections");
    LidarDecodedFrame<Pt> f(902, 256);
    f.fParam.rotation_flag = 10240;
    f.fParam.firetimes_flag = true;
    f.fParam.distance_correction_flag = false;
    std::ofstream out(argv[1], std::ios::binary);
    require(out.is_open(), "Cannot open frame output");
    std::vector<P> frame;
    frame.reserve(rays);
    long total = 0, num_foreground = 0;
    for (int k = 0; k < 900; k++) {
        frame.clear();
        unsigned valid = 0;
        for (int j = 0; j < 900; j++) {
            read_exact(in, b, 880);
            require(get(b + 8) == 864 && get(b + 12) == 864 && get(b + 58) == 0x0401ffee,
                    "Invalid packet header");
            require(get(b + 4) == unsigned(k % 10 * 100000 + (j * 100000 + 50000) / 900),
                    "Unexpected packet microseconds");
            require(get(b) == 1797897600u + k / 10, "Unexpected packet seconds");
            require(get(b + 872) == unsigned(k * 900 + j), "Unexpected packet sequence");
            crc(b + 70, 772);
            crc(b + 846, 30);
            require(b[70] + 256 * b[71] == j * 40 && b[456] + 256 * b[457] == j * 40 + 20,
                    "Unexpected azimuth");
            unsigned sum = 0;
            for (int m = 30; m < 50; m += 2)
                sum += b[m] * 256 + b[m + 1];
            while (sum > 65535)
                sum = (sum & 65535) + (sum >> 16);
            require(sum == 65535, "Invalid IP checksum");
            UdpPacket packet(b + 58, 822);
            require(!sdk.DecodePacket(f, packet, j), "SDK failed to decode packet");
            if (f.scan_complete) {
                require(j == 0, "Unexpected frame boundary");
                require(!sdk.DecodePacket(f, packet, j), "SDK failed to decode packet");
            }
            require(!sdk.ComputeXYZI(f, j), "SDK failed to compute XYZI");
            require(f.valid_points[j] == 256, "Unexpected point count");
            for (int i = 0; i < 256; i++) {
                int n = j * 256 + i;
                auto &p = f.points[n];
                float d = sqrtf(p.x * p.x + p.y * p.y + p.z * p.z);
                unsigned r = unit(b, i);
                require(fabs(d - .004 * r) < .0002, "Decoded distance mismatch");
                if (!r)
                    continue;
                valid++;
                bool changed = r + 100 < far[n] || missing[n] >= 4;
                num_foreground += changed;
                // Save all changing rays and a uniform deterministic sample of static context.
                // All raw packets, channels and ranges above have been decoded and checked.
                if (!changed && (n * 2654435769u >> 27) > 1)
                    continue;
                frame.push_back({p.x, p.y, p.z, static_cast<unsigned short>(n / 128),
                                 static_cast<unsigned char>(p.intensity),
                                 static_cast<unsigned char>(changed)});
            }
        }
        double end = f.frame_end_timestamp;
        require(std::abs(end - (1797897600. + .1 * k + .099944)) < .00001,
                "Unexpected sweep end time");
        unsigned count = static_cast<unsigned>(frame.size());
        out.write(reinterpret_cast<const char *>(&end), 8);
        out.write(reinterpret_cast<const char *>(&valid), 4);
        out.write(reinterpret_cast<const char *>(&count), 4);
        out.write(reinterpret_cast<const char *>(frame.data()), count * sizeof(P));
        require(out.good(), "Frame output failed");
        total += valid;
        f.packet_num = 0;
    }
    out.close();
    require(out.good(), "Frame output failed");
    printf("frames 900 packets 810000 points %ld foreground %ld\n", total, num_foreground);
} catch (const std::exception &error) {
    std::fprintf(stderr, "decode: %s\n", error.what());
    return 1;
}
