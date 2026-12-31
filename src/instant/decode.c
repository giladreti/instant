/* Decodes both lenses of a clip in the graphics chip, whose memory the pictures stay in: for chip.py, by way of ctypes. Built when it is first used, see native.py.
 * Says "failed" when anything at all is odd, as the libraries only leave out a picture they did not get. */
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/hwcontext.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

typedef struct { void *display; unsigned int quirks; } VaapiDevice;               /* AVVAAPIDeviceContext and AVVAAPIFramesContext, whose header needs libva's */
typedef struct { void *attributes; int nb_attributes; unsigned int *surfaces; int many; } VaapiFrames;
enum { WAITING = 32, PACKETS = 4096 };

typedef struct {
  AVCodecContext *codec;
  AVPacket *packets[PACKETS];               /* read, not decoded yet: the other lens's came first */
  AVFrame *ready[WAITING];
  int stream, first, many, ended, at, left;
  double unit;
} Lens;

typedef int Sync(void *display, unsigned int surface);                         /* vaSyncSurface */

typedef struct {
  Sync *sync;
  void *display;
  AVFormatContext *file;
  AVBufferRef *device;
  AVPacket *packet;
  AVFrame *frame;
  Lens lens[2];
  double start;
  char said[300];
} Decoder;

/* Intel's video engines hang when they get large pictures of two at once, be it two decoders or a decoder and an encoder. Who gives them work holds this until it is done; encode.c gets it, too */
static pthread_mutex_t engine = PTHREAD_MUTEX_INITIALIZER;
void *decoder_engine(void) { return &engine; }

static _Thread_local Decoder *now;
static void log_line(void *who, int level, const char *format, va_list args) {
  if (level <= AV_LOG_ERROR && now && !now->said[0]) vsnprintf(now->said, sizeof now->said, format, args);
}
static int failed(Decoder *d, const char *what, int code) {
  char why[100] = "";
  if (code) av_strerror(code, why, sizeof why);
  if (!d->said[0]) snprintf(d->said, sizeof d->said, "%s %s", what, why);
  return -1;
}
static enum AVPixelFormat only_vaapi(AVCodecContext *c, const enum AVPixelFormat *f) {
  for (; *f != AV_PIX_FMT_NONE; f++) if (*f == AV_PIX_FMT_VAAPI) return *f;
  return AV_PIX_FMT_NONE;
}

const char *decoder_said(Decoder *d) { return d->said; }

void decoder_close(Decoder *d) {
  for (int i = 0; i < 2; i++) {
    Lens *l = &d->lens[i];
    while (l->many) { av_frame_free(&l->ready[l->first]); l->first = (l->first + 1) % WAITING; l->many--; }
    while (l->left) { av_packet_free(&l->packets[l->at]); l->at = (l->at + 1) % PACKETS; l->left--; }
    avcodec_free_context(&l->codec);
  }
  av_frame_free(&d->frame); av_packet_free(&d->packet); avformat_close_input(&d->file); av_buffer_unref(&d->device);
  av_free(d);
}

/* display: libva's, initialised; sync: its vaSyncSurface. start: seconds from the clip's; the first picture is the one at or after it. more: how many pictures somebody may keep. Returns NULL without memory;
 * look at decoder_said */
Decoder *decoder_open(const char *path, void *display, Sync *sync, double start, int more) {
  Decoder *d = av_mallocz(sizeof *d);
  int e;
  if (!d) return d;
  av_log_set_callback(log_line);
  now = d;
  d->start = start; d->sync = sync; d->display = display;
  if (!(d->device = av_hwdevice_ctx_alloc(AV_HWDEVICE_TYPE_VAAPI))) return failed(d, "no VAAPI", 0), d;
  ((VaapiDevice *)((AVHWDeviceContext *)d->device->data)->hwctx)->display = display;
  if ((e = av_hwdevice_ctx_init(d->device)) < 0) return failed(d, "VAAPI", e), d;
  if ((e = avformat_open_input(&d->file, path, NULL, NULL)) < 0 || (e = avformat_find_stream_info(d->file, NULL)) < 0) return failed(d, "the clip", e), d;
  d->packet = av_packet_alloc(); d->frame = av_frame_alloc();
  int n = 0;
  for (unsigned i = 0; i < d->file->nb_streams; i++) d->file->streams[i]->discard = AVDISCARD_ALL;
  for (unsigned i = 0; i < d->file->nb_streams && n < 2; i++) {
    AVStream *s = d->file->streams[i];
    if (s->codecpar->codec_type != AVMEDIA_TYPE_VIDEO) continue;
    Lens *l = &d->lens[1 - n++];                                               /* the first track is the right lens */
    const AVCodec *c = avcodec_find_decoder(s->codecpar->codec_id);
    if (!c || !(l->codec = avcodec_alloc_context3(c))) return failed(d, "no decoder", 0), d;
    s->discard = AVDISCARD_DEFAULT; l->stream = i; l->unit = av_q2d(s->time_base);
    avcodec_parameters_to_context(l->codec, s->codecpar);
    l->codec->pkt_timebase = s->time_base; l->codec->hw_device_ctx = av_buffer_ref(d->device); l->codec->get_format = only_vaapi;
    l->codec->thread_count = 1; l->codec->extra_hw_frames = more;
    if ((e = avcodec_open2(l->codec, c, NULL)) < 0) return failed(d, "the decoder", e), d;
  }
  if (n < 2) return failed(d, "fewer than two tracks", 0), d;
  int64_t begin = d->file->start_time == AV_NOPTS_VALUE ? 0 : d->file->start_time;
  d->start += begin / (double)AV_TIME_BASE;
  if (start > 0 && (e = avformat_seek_file(d->file, -1, INT64_MIN, (int64_t)(d->start * AV_TIME_BASE), (int64_t)(d->start * AV_TIME_BASE), 0)) < 0) return failed(d, "no way to the first picture", e), d;
  return d;
}

/* Has the decoder's pictures, if there are any, wait in the lens's line */
static int fetch(Decoder *d, Lens *l) {
  for (;;) {
    int e = avcodec_receive_frame(l->codec, d->frame);
    if (e == AVERROR(EAGAIN) || e == AVERROR_EOF) return 0;
    if (e < 0) return failed(d, "decoding", e);
    if (d->frame->format != AV_PIX_FMT_VAAPI || d->frame->decode_error_flags || d->frame->flags & AV_FRAME_FLAG_CORRUPT) return failed(d, "a broken picture", 0);
    if (d->frame->best_effort_timestamp != AV_NOPTS_VALUE && d->frame->best_effort_timestamp * l->unit < d->start) { av_frame_unref(d->frame); continue; }
    if (l->many == WAITING) return failed(d, "too many pictures at once", 0);
    AVFrame *f = av_frame_alloc();
    av_frame_move_ref(f, d->frame);
    l->ready[(l->first + l->many++) % WAITING] = f;
  }
}

/* Until this lens has a packet. 0 at the end of the file */
static int read_for(Decoder *d, Lens *want) {
  while (!want->left) {
    int e = av_read_frame(d->file, d->packet);
    if (e == AVERROR_EOF) return 0;
    if (e < 0) return failed(d, "reading", e);
    for (int i = 0; i < 2; i++) {
      Lens *l = &d->lens[i];
      if (d->packet->stream_index != l->stream) continue;
      if (l->left == PACKETS) return failed(d, "the tracks are too far apart", 0);
      l->packets[(l->at + l->left++) % PACKETS] = av_packet_clone(d->packet);
    }
    av_packet_unref(d->packet);
  }
  return 1;
}

/* Has this lens's decoder work on a packet, NULL at the end, and waits for it. Which surface it went to nobody says, so wait for them all */
static int decode(Decoder *d, Lens *l, AVPacket *p) {
  int e = avcodec_send_packet(l->codec, p);
  if (e < 0) return failed(d, "decoding", e);
  if (l->codec->hw_frames_ctx) {
    VaapiFrames *f = ((AVHWFramesContext *)l->codec->hw_frames_ctx->data)->hwctx;
    for (int k = 0; k < f->many; k++) if (d->sync(d->display, f->surfaces[k])) return failed(d, "waiting for a picture", 0);
  }
  return 0;
}

/* The next picture of each lens, left first: their surfaces, and what to give back to decoder_free. 1, 0 at the end, -1 when it failed */
int decoder_next(Decoder *d, unsigned int surface[2], void *frame[2]) {
  now = d;
  for (int i = 0; i < 2; i++) {
    Lens *l = &d->lens[i];
    while (!d->said[0] && !l->many) {
      if (l->ended) return 0;
      int more = read_for(d, l), e;
      if (more < 0) return -1;
      AVPacket *p = more ? l->packets[l->at] : NULL;
      if (more) { l->at = (l->at + 1) % PACKETS; l->left--; } else l->ended = 1;
      pthread_mutex_lock(&engine);
      e = decode(d, l, p);
      pthread_mutex_unlock(&engine);
      av_packet_free(&p);
      if (e < 0) return -1;
      if (fetch(d, l) < 0) return -1;
    }
  }
  if (d->said[0]) return -1;
  for (int i = 0; i < 2; i++) {
    Lens *l = &d->lens[i];
    AVFrame *f = l->ready[l->first];
    l->first = (l->first + 1) % WAITING; l->many--;
    surface[i] = (unsigned int)(uintptr_t)f->data[3];
    frame[i] = f;
  }
  return 1;
}

void decoder_free(void *frame) { AVFrame *f = frame; av_frame_free(&f); }
