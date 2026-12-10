// VideoDecoder.h — giải mã H.264 bằng FFmpeg; thử card đồ hoạ (D3D11VA) rồi mới tới CPU.
#pragma once
#include <QImage>
#include <functional>

extern "C" {
#include <libavcodec/avcodec.h>
#include <libavutil/hwcontext.h>
#include <libswscale/swscale.h>
}

class VideoDecoder
{
public:
    VideoDecoder() = default;
    ~VideoDecoder();
    VideoDecoder(const VideoDecoder &) = delete;
    VideoDecoder &operator=(const VideoDecoder &) = delete;

    bool open(bool tryHw);
    bool usingHw() const { return m_hw; }
    // Giải mã 1 gói; mỗi khung hình ra gọi cb(frame ở bộ nhớ thường). false = lỗi giải mã.
    bool decode(const uint8_t *data, int size, const std::function<void(AVFrame *)> &cb);
    // Thu nhỏ khung hình vừa khung maxW x maxH (giữ tỉ lệ), trả về ảnh RGB32.
    QImage toImage(AVFrame *f, int maxW, int maxH);
    // Như toImage nhưng dùng bộ chuyển đổi riêng (gọi được từ luồng khác, vd. vẽ lại khung cũ cho nét)
    static QImage scale(SwsContext *&sws, AVFrame *f, int maxW, int maxH);

private:
    static enum AVPixelFormat pickHwFormat(AVCodecContext *ctx, const enum AVPixelFormat *fmts);
    void close();

    AVCodecContext *m_ctx = nullptr;
    AVBufferRef *m_hwDevice = nullptr;
    AVFrame *m_frame = nullptr;
    AVFrame *m_swFrame = nullptr;
    AVPacket *m_pkt = nullptr;
    SwsContext *m_sws = nullptr;
    bool m_hw = false;
};
