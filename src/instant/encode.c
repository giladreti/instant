/* Encodes pictures from memory for chip.py, by way of ctypes, and writes them as NUT to a pipe, from which an ffmpeg takes them as they are into the video. So no picture goes through a pipe.
 * The settings come by the names ffmpeg's command line has, and the pictures come out as from there. Built when it is first used, see native.py */
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/hwcontext.h>
#include <libavutil/opt.h>
#include <libavutil/eval.h>
#include <libavutil/pixdesc.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

typedef struct { void *display; unsigned int quirks; } VaapiDevice;               /* AVVAAPIDeviceContext, whose header needs libva's */

typedef struct {
  AVFormatContext *file;
  AVStream *stream;
  AVCodecContext *codec;
  AVFrame *frame, *ready;               /* ready: for the graphics chip, the same picture with its two colours side by side */
  AVBufferRef *chip;
  pthread_mutex_t *engine;              /* held while the chip encodes: see decode.c. NULL without one */
  enum AVPixelFormat format;
  AVPacket *packet;
  int pipe;
  int64_t next;
  const AVCodec *kind;
  char *options;
  /* The chip's quick encoder, 0 in `quick` for any other. It only knows a fixed quality, so the bitrate is kept here: every group of pictures has a quality of its own, which is an encoder of its own */
  int quick, q, first;                  /* q: of the pictures; first: of the group's first one, the same all the time, as the headers name it and must not change */
  int group, inside;                    /* pictures in a group, those of this one so far */
  double bits, start, wanted, over;     /* of this group; of its first picture; of a group; what all groups had too much */
  char said[300];
} Encoder;

static int failed(Encoder *e, const char *what, int code) {
  char why[100] = "";
  if (code) av_strerror(code, why, sizeof why);
  if (!e->said[0]) snprintf(e->said, sizeof e->said, "%s %s", what, why);
  return code == AVERROR(EPIPE) ? -2 : -1;
}
static int to_pipe(void *at, uint8_t *data, int size) {
  for (int done = 0; done < size;) {
    ssize_t n = write(*(int *)at, data + done, size - done);
    if (n < 0 && errno != EINTR) return AVERROR(errno);
    if (n > 0) done += n;
  }
  return size;
}
static void nothing(void *at, uint8_t *data) {}

const char *encoder_said(Encoder *e) { return e->said; }

void encoder_close(Encoder *e) {
  if (e->file) { if (e->file->pb) { av_freep(&e->file->pb->buffer); avio_context_free(&e->file->pb); } avformat_free_context(e->file); }
  avcodec_free_context(&e->codec); av_frame_free(&e->frame); av_frame_free(&e->ready); av_buffer_unref(&e->chip); av_packet_free(&e->packet);
  av_free(e->options); av_free(e);
}

/* The encoder gets its pictures in the chip's memory */
static int on_chip(Encoder *e, const char *device, void *display) {
  AVBufferRef *frames;
  int x = 0;
  if (!display) x = av_hwdevice_ctx_create(&e->chip, AV_HWDEVICE_TYPE_VAAPI, device, NULL, 0);
  else if (!(e->chip = av_hwdevice_ctx_alloc(AV_HWDEVICE_TYPE_VAAPI))) x = AVERROR(ENOMEM);
  else { ((VaapiDevice *)((AVHWDeviceContext *)e->chip->data)->hwctx)->display = display; x = av_hwdevice_ctx_init(e->chip); }
  if (x < 0) return x;
  if (!(frames = av_hwframe_ctx_alloc(e->chip))) return AVERROR(ENOMEM);
  AVHWFramesContext *f = (void *)frames->data;
  f->format = AV_PIX_FMT_VAAPI; f->sw_format = e->format == AV_PIX_FMT_YUV420P ? AV_PIX_FMT_NV12 : AV_PIX_FMT_P010;
  f->width = e->codec->width; f->height = e->codec->height;
  if ((x = av_hwframe_ctx_init(frames)) < 0) { av_buffer_unref(&frames); return x; }
  e->codec->hw_frames_ctx = frames; e->codec->pix_fmt = AV_PIX_FMT_VAAPI;
  if (!(e->ready = av_frame_alloc())) return AVERROR(ENOMEM);
  e->ready->format = f->sw_format; e->ready->width = f->width; e->ready->height = f->height;
  return av_frame_get_buffer(e->ready, 0);
}

/* data to e->ready, and from there to a new f of the chip */
static int to_chip(Encoder *e, const uint8_t *data, AVFrame *f) {
  int w = e->codec->width, h = e->codec->height, x;
  if (e->format == AV_PIX_FMT_YUV420P) {
    const uint8_t *u = data + (size_t)w * h, *v = u + (size_t)w * h / 4;
    for (int y = 0; y < h; y++) memcpy(e->ready->data[0] + (size_t)y * e->ready->linesize[0], data + (size_t)y * w, w);
    for (int y = 0; y < h / 2; y++, u += w / 2, v += w / 2) {
      uint8_t *restrict to = e->ready->data[1] + (size_t)y * e->ready->linesize[1];
      for (int i = 0; i < w / 2; i++) { to[2 * i] = u[i]; to[2 * i + 1] = v[i]; }
    }
  } else {                              /* the ten bits are the upper ones there */
    const uint16_t *p = (const void *)data, *u = p + (size_t)w * h, *v = u + (size_t)w * h / 4;
    for (int y = 0; y < h; y++, p += w) {
      uint16_t *restrict to = (void *)(e->ready->data[0] + (size_t)y * e->ready->linesize[0]);
      for (int i = 0; i < w; i++) to[i] = p[i] << 6;
    }
    for (int y = 0; y < h / 2; y++, u += w / 2, v += w / 2) {
      uint16_t *restrict to = (void *)(e->ready->data[1] + (size_t)y * e->ready->linesize[1]);
      for (int i = 0; i < w / 2; i++) { to[2 * i] = u[i] << 6; to[2 * i + 1] = v[i] << 6; }
    }
  }
  if ((x = av_hwframe_get_buffer(e->codec->hw_frames_ctx, f, 0)) < 0) return x;
  return av_hwframe_transfer_data(f, e->ready, 0);
}

/* Another codec in place of e->codec, with the same pictures in the chip's memory. 0, or -1 with the reason in `said` */
static int begin(Encoder *e) {
  AVCodecContext *o = e->codec, *c = avcodec_alloc_context3(e->kind);
  AVDictionary *set = NULL;
  char q[100];
  int x;
  if (!c) return failed(e, "no encoder", 0);
  c->width = o->width; c->height = o->height; c->pix_fmt = o->pix_fmt; c->time_base = o->time_base; c->framerate = o->framerate;
  c->color_range = o->color_range; c->color_primaries = o->color_primaries; c->color_trc = o->color_trc; c->colorspace = o->colorspace;
  c->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
  if (o->hw_frames_ctx) { c->hw_frames_ctx = av_buffer_ref(o->hw_frames_ctx); av_dict_set(&set, "async_depth", "1", 0); }             /* so a picture is done when its packet is there */
  av_dict_set(&set, "threads", "auto", 0);
  x = av_dict_parse_string(&set, e->options, "=", "\n", 0);
  if (e->quick) {
    snprintf(q, sizeof q, "low_power=1:rc_mode=CQP:qp=%d:i_qfactor=.000001:i_qoffset=%d", e->q, e->first);
    av_dict_set(&set, "b", NULL, 0); av_dict_set(&set, "compression_level", NULL, 0);
    if (x >= 0) x = av_dict_parse_string(&set, q, "=", ":", 0);
  }
  if (x < 0 || (x = avcodec_open2(c, e->kind, &set)) < 0) { av_dict_free(&set); avcodec_free_context(&c); return failed(e, "the encoder", x); }
  AVDictionaryEntry *left = av_dict_get(set, "", NULL, AV_DICT_IGNORE_SUFFIX);
  if (left) failed(e, left->key, AVERROR_OPTION_NOT_FOUND);
  av_dict_free(&set);
  avcodec_free_context(&e->codec);
  e->codec = c;
  e->inside = 0; e->bits = 0;
  return left ? -1 : 0;
}

/* device: of the graphics chip, display: libva's for it if there is one already; or NULL for an encoder on the processor. options: "name=value" one a line. space: the matrix, by ffmpeg's name; the others are BT.709.
 * With a compression_level above 7, the driver's quickest, it is the chip's quick encoder, if there is one; a group may then have a few pictures less. Look at encoder_said */
Encoder *encoder_open(int pipe, const char *name, int w, int h, const char *format, int rate, int per, int full, const char *space, const char *device, void *display, void *engine, const char *options) {
  Encoder *e = av_mallocz(sizeof *e);
  int x;
  if (!e) return e;
  av_log_set_level(AV_LOG_ERROR);
  e->pipe = pipe; e->engine = device ? engine : NULL; e->options = av_strdup(options);
  e->kind = avcodec_find_encoder_by_name(name);
  if (!e->options || !e->kind || !(e->codec = avcodec_alloc_context3(e->kind))) return failed(e, "no encoder", 0), e;
  e->codec->width = w; e->codec->height = h; e->codec->pix_fmt = e->format = av_get_pix_fmt(format);
  e->codec->time_base = (AVRational){per, rate}; e->codec->framerate = (AVRational){rate, per};
  e->codec->color_range = full ? AVCOL_RANGE_JPEG : AVCOL_RANGE_MPEG; e->codec->color_primaries = AVCOL_PRI_BT709; e->codec->color_trc = AVCOL_TRC_BT709;
  e->codec->colorspace = av_color_space_from_name(space);
  if (device && (x = on_chip(e, device, display)) < 0) return failed(e, "the graphics chip", x), e;
  if (device) {
    AVDictionary *set = NULL;
    av_dict_parse_string(&set, options, "=", "\n", 0);
    AVDictionaryEntry *b = av_dict_get(set, "b", NULL, 0), *g = av_dict_get(set, "g", NULL, 0), *level = av_dict_get(set, "compression_level", NULL, 0);
    e->quick = level && atoi(level->value) > 7 && b && g && atoi(g->value) > 4;
    if (e->quick) { e->group = atoi(g->value); e->wanted = av_strtod(b->value, NULL) * e->group * per / rate; e->q = 35; e->first = 33; }
    av_dict_free(&set);
    av_log_set_level(AV_LOG_QUIET);
    if (e->quick && begin(e) < 0) { e->quick = 0; e->said[0] = 0; }           /* then the usual one */
    av_log_set_level(AV_LOG_ERROR);
  }
  if (!e->quick && begin(e) < 0) return e;
  e->frame = av_frame_alloc(); e->packet = av_packet_alloc();
  return e;
}

/* Only when the quality of the first pictures is known, as the file's header names it */
static int header(Encoder *e) {
  int x;
  if ((x = avformat_alloc_output_context2(&e->file, NULL, "nut", NULL)) < 0) return failed(e, "NUT", x);
  e->file->pb = avio_alloc_context(av_malloc(1 << 16), 1 << 16, 1, &e->pipe, NULL, to_pipe, NULL);
  e->file->flags |= AVFMT_FLAG_FLUSH_PACKETS;
  e->stream = avformat_new_stream(e->file, NULL);
  avcodec_parameters_from_context(e->stream->codecpar, e->codec);
  char made[100];                       /* as ffmpeg notes it */
  snprintf(made, sizeof made, LIBAVCODEC_IDENT " %s", e->kind->name);
  av_dict_set(&e->stream->metadata, "encoder", made, 0);
  e->stream->time_base = e->codec->time_base; e->stream->avg_frame_rate = e->codec->framerate;
  if ((x = avformat_write_header(e->file, NULL)) < 0) return failed(e, "the video", x);
  return 0;
}

/* A step of quality makes a sixth of the bits. How many steps down for so many times the bits */
#define STEPS(times) (log2(times) * 4.0)
static int within(int q, int low, int high) { return q < low ? low : q > high ? high : q; }

/* The quality of the next group, by what this one had, which would have had `bits` altogether. At most a tenth more or less than usual makes up for the groups before */
static int next_group(Encoder *e, double bits) {
  double left = e->wanted - e->over / 8, low = e->wanted * .9, high = e->wanted * 1.1;
  left = left < low ? low : left > high ? high : left;
  e->q = within(e->q + (int)lrint(STEPS(bits / left)), 12, 50);
  avcodec_send_frame(e->codec, NULL);
  return begin(e);
}

/* f, NULL at the end, and the packets that come of it */
static int encode(Encoder *e, AVFrame *f) {
  int x;
  if (e->quick && f) {
    /* Too far off to wait for the end: other pictures, or the first ones */
    double all = e->inside > 4 && e->inside < e->group * 3 / 4 ? e->bits + (e->bits - e->start) / (e->inside - 1) * (e->group - e->inside) : 0;
    if (e->inside == e->group) all = e->bits, e->over += e->bits - e->wanted;
    else if (all < e->wanted * 1.6 && (all > e->wanted * .5 || e->next > e->group)) all = 0;
    else if (all) e->over += e->bits - e->wanted * e->inside / e->group;
    if (all && next_group(e, all) < 0) return -1;
    if (!e->file) {                                                         /* a try of the first picture: a group has about eight times the bits */
      if ((x = avcodec_send_frame(e->codec, f)) < 0 || (x = avcodec_receive_packet(e->codec, e->packet)) < 0) return failed(e, "encoding", x);
      e->first = within(e->first + (int)lrint(STEPS(e->packet->size * 8. * 8 / e->wanted)), 10, 48); e->q = e->first + 2;
      av_packet_unref(e->packet);
      if (begin(e) < 0) return -1;
    }
  }
  if (!e->file && (x = header(e)) < 0) return x;
  if ((x = avcodec_send_frame(e->codec, f)) < 0) return failed(e, "encoding", x);
  while ((x = avcodec_receive_packet(e->codec, e->packet)) >= 0) {
    e->bits += e->packet->size * 8.;
    if (!e->inside++) e->start = e->bits;
    e->packet->stream_index = 0;
    av_packet_rescale_ts(e->packet, e->codec->time_base, e->stream->time_base);
    if ((x = av_write_frame(e->file, e->packet)) < 0) return failed(e, "writing", x);
    av_packet_unref(e->packet);
  }
  return x == AVERROR(EAGAIN) || x == AVERROR_EOF ? 0 : failed(e, "encoding", x);
}

static void about(Encoder *e, AVFrame *f) {
  f->pts = e->next++; f->duration = 1;
  f->color_range = e->codec->color_range; f->color_primaries = e->codec->color_primaries; f->color_trc = e->codec->color_trc; f->colorspace = e->codec->colorspace;
}

static int alone(Encoder *e, AVFrame *f) {
  if (e->engine) pthread_mutex_lock(e->engine);
  int x = encode(e, f);
  if (e->engine) pthread_mutex_unlock(e->engine);
  if (f) av_frame_unref(f);
  return x;
}

/* An empty picture in the chip's memory, for somebody else to fill: its surface, or -1. encoder_filled encodes it */
int64_t encoder_empty(Encoder *e) {
  int x;
  if (e->said[0]) return -1;
  if ((x = av_hwframe_get_buffer(e->codec->hw_frames_ctx, e->frame, 0)) < 0) return failed(e, "the graphics chip", x);
  return (int64_t)(uintptr_t)e->frame->data[3];
}
int encoder_filled(Encoder *e) { about(e, e->frame); return alone(e, e->frame); }

/* A picture as it lies in a file; it is copied, so its memory is free again afterwards. NULL at the end. 0, -1, or -2 if nobody reads the pipe any more */
int encoder_give(Encoder *e, uint8_t *data) {
  AVFrame *f = NULL;
  int x;
  if (e->said[0]) return -1;
  if (data) {
    f = e->frame;
    if (e->chip && (x = to_chip(e, data, f)) < 0) { av_frame_unref(f); return failed(e, "the graphics chip", x); }
    int unit = av_pix_fmt_desc_get(e->format)->comp[0].depth > 8 ? 2 : 1, w = e->codec->width, h = e->codec->height, size = w * h * 3 / 2 * unit;
    about(e, f);
    if (!e->chip) {
      f->width = w; f->height = h; f->format = e->format;
      f->linesize[0] = w * unit; f->linesize[1] = f->linesize[2] = w / 2 * unit;
      f->buf[0] = av_buffer_create(data, size, nothing, NULL, AV_BUFFER_FLAG_READONLY);
      f->data[0] = f->buf[0]->data; f->data[1] = f->data[0] + (size_t)w * h * unit; f->data[2] = f->data[1] + (size_t)w * h / 4 * unit;
    }
  }
  if ((x = alone(e, f)) < 0) return x;
  if (!data && (x = av_write_trailer(e->file)) < 0) return failed(e, "writing", x);
  return 0;
}
