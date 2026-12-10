#include "VideoDecoder.h"

#include <algorithm>
#include <cstring>

extern "C" {
#include <libavutil/pixdesc.h>
}

namespace {
#ifdef _WIN32
const AVHWDeviceType kHwType = AV_HWDEVICE_TYPE_D3D11VA;
const AVPixelFormat kHwPixFmt = AV_PIX_FMT_D3D11;
#else
const AVHWDeviceType kHwType = AV_HWDEVICE_TYPE_VAAPI;
const AVPixelFormat kHwPixFmt = AV_PIX_FMT_VAAPI;
#endif
} // namespace

VideoDecoder::~VideoDecoder()
{
    close();
}

void VideoDecoder::close()
{
    if (m_sws)
        sws_freeContext(m_sws);
    m_sws = nullptr;
    if (m_pkt)
        av_packet_free(&m_pkt);
    if (m_frame)
        av_frame_free(&m_frame);
    if (m_swFrame)
        av_frame_free(&m_swFrame);
    if (m_ctx)
        avcodec_free_context(&m_ctx);
    if (m_hwDevice)
        av_buffer_unref(&m_hwDevice);
    m_hw = false;
}

enum AVPixelFormat VideoDecoder::pickHwFormat(AVCodecContext *, const enum AVPixelFormat *fmts)
{
    for (const AVPixelFormat *p = fmts; *p != AV_PIX_FMT_NONE; ++p)
        if (*p == kHwPixFmt)
            return *p;
    for (const AVPixelFormat *p = fmts; *p != AV_PIX_FMT_NONE; ++p) {   // card không hỗ trợ → định dạng CPU
        const AVPixFmtDescriptor *d = av_pix_fmt_desc_get(*p);
        if (d && !(d->flags & AV_PIX_FMT_FLAG_HWACCEL))
            return *p;
    }
    return fmts[0];
}

bool VideoDecoder::open(bool tryHw)
{
    close();
    const AVCodec *codec = avcodec_find_decoder(AV_CODEC_ID_H264);
    if (!codec)
        return false;
    m_ctx = avcodec_alloc_context3(codec);
    if (!m_ctx)
        return false;
    m_ctx->flags |= AV_CODEC_FLAG_LOW_DELAY;           // không giữ hình lại → trễ thấp
    m_ctx->thread_type = FF_THREAD_SLICE;
    m_ctx->thread_count = 2;
    if (tryHw && av_hwdevice_ctx_create(&m_hwDevice, kHwType, nullptr, nullptr, 0) == 0) {
        m_ctx->hw_device_ctx = av_buffer_ref(m_hwDevice);
        m_ctx->get_format = &VideoDecoder::pickHwFormat;
        m_hw = true;
    }
    if (avcodec_open2(m_ctx, codec, nullptr) < 0) {
        if (!m_hw)
            return false;
        close();                                        // GPU mở lỗi → mở lại bằng CPU
        return open(false);
    }
    m_frame = av_frame_alloc();
    m_swFrame = av_frame_alloc();
    m_pkt = av_packet_alloc();
    return m_frame && m_swFrame && m_pkt;
}

bool VideoDecoder::decode(const uint8_t *data, int size, const std::function<void(AVFrame *)> &cb)
{
    av_packet_unref(m_pkt);
    if (av_new_packet(m_pkt, size) < 0)
        return false;
    std::memcpy(m_pkt->data, data, size);
    if (avcodec_send_packet(m_ctx, m_pkt) < 0)
        return false;
    while (true) {
        int r = avcodec_receive_frame(m_ctx, m_frame);
        if (r == AVERROR(EAGAIN) || r == AVERROR_EOF)
            return true;
        if (r < 0)
            return false;
        if (m_frame->format == kHwPixFmt) {             // khung trên card đồ hoạ → chép về RAM (NV12)
            av_frame_unref(m_swFrame);
            if (av_hwframe_transfer_data(m_swFrame, m_frame, 0) < 0)
                return false;
            cb(m_swFrame);
        } else {
            cb(m_frame);
        }
        av_frame_unref(m_frame);
    }
}

QImage VideoDecoder::toImage(AVFrame *f, int maxW, int maxH)
{
    return scale(m_sws, f, maxW, maxH);
}

QImage VideoDecoder::scale(SwsContext *&m_sws, AVFrame *f, int maxW, int maxH)
{
    double scale = std::min({double(maxW) / f->width, double(maxH) / f->height, 1.0});
    int w = std::max(2, int(f->width * scale) & ~1);
    int h = std::max(2, int(f->height * scale) & ~1);
    int flags = scale < 0.6 ? SWS_FAST_BILINEAR : SWS_BILINEAR;
    m_sws = sws_getCachedContext(m_sws, f->width, f->height, AVPixelFormat(f->format), w, h,
                                 AV_PIX_FMT_BGRA, flags, nullptr, nullptr, nullptr);
    if (!m_sws)
        return {};
    QImage img(w, h, QImage::Format_RGB32);            // BGRA trong bộ nhớ = RGB32 của Qt
    uint8_t *dst[4] = {img.bits(), nullptr, nullptr, nullptr};
    int dstStride[4] = {int(img.bytesPerLine()), 0, 0, 0};
    sws_scale(m_sws, f->data, f->linesize, 0, f->height, dst, dstStride);
    return img;
}
