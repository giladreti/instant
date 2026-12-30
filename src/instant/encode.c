/* Encodes pictures from memory for chip.py, by way of ctypes, and writes them as NUT to a pipe, from which an ffmpeg takes them as they are into the video. So no picture goes through a pipe.
 * The settings come by the names ffmpeg's command line has, and the pictures come out as from there. Built when it is first used, see native.py */
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/opt.h>
#include <libavutil/pixdesc.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

typedef struct {
  AVFormatContext *file;
  AVStream *stream;
  AVCodecContext *codec;
  AVFrame *frame;
  AVPacket *packet;
  int pipe;
  int64_t next;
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
  avcodec_free_context(&e->codec); av_frame_free(&e->frame); av_packet_free(&e->packet);
  av_free(e);
}

/* options: "name=value" one a line. space: the matrix, by ffmpeg's name; the others are BT.709. Look at encoder_said */
Encoder *encoder_open(int pipe, const char *name, int w, int h, const char *format, int rate, int per, int full, const char *space, const char *options) {
  Encoder *e = av_mallocz(sizeof *e);
  AVDictionary *set = NULL;
  int x;
  if (!e) return e;
  av_log_set_level(AV_LOG_ERROR);
  e->pipe = pipe;
  const AVCodec *c = avcodec_find_encoder_by_name(name);
  if (!c || !(e->codec = avcodec_alloc_context3(c))) return failed(e, "no encoder", 0), e;
  e->codec->width = w; e->codec->height = h; e->codec->pix_fmt = av_get_pix_fmt(format);
  e->codec->time_base = (AVRational){per, rate}; e->codec->framerate = (AVRational){rate, per};
  e->codec->color_range = full ? AVCOL_RANGE_JPEG : AVCOL_RANGE_MPEG; e->codec->color_primaries = AVCOL_PRI_BT709; e->codec->color_trc = AVCOL_TRC_BT709;
  e->codec->colorspace = av_color_space_from_name(space);
  e->codec->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
  av_dict_set(&set, "threads", "auto", 0);
  if ((x = av_dict_parse_string(&set, options, "=", "\n", 0)) < 0 || (x = avcodec_open2(e->codec, c, &set)) < 0) { av_dict_free(&set); return failed(e, "the encoder", x), e; }
  AVDictionaryEntry *left = av_dict_get(set, "", NULL, AV_DICT_IGNORE_SUFFIX);
  if (left) failed(e, left->key, AVERROR_OPTION_NOT_FOUND);
  av_dict_free(&set);
  if (left) return e;
  if ((x = avformat_alloc_output_context2(&e->file, NULL, "nut", NULL)) < 0) return failed(e, "NUT", x), e;
  e->file->pb = avio_alloc_context(av_malloc(1 << 16), 1 << 16, 1, &e->pipe, NULL, to_pipe, NULL);
  e->file->flags |= AVFMT_FLAG_FLUSH_PACKETS;
  e->stream = avformat_new_stream(e->file, NULL);
  avcodec_parameters_from_context(e->stream->codecpar, e->codec);
  char made[100];                       /* as ffmpeg notes it */
  snprintf(made, sizeof made, LIBAVCODEC_IDENT " %s", name);
  av_dict_set(&e->stream->metadata, "encoder", made, 0);
  e->stream->time_base = e->codec->time_base; e->stream->avg_frame_rate = e->codec->framerate;
  e->frame = av_frame_alloc(); e->packet = av_packet_alloc();
  if ((x = avformat_write_header(e->file, NULL)) < 0) failed(e, "the video", x);
  return e;
}

/* A picture as it lies in a file; x264 and x265 copy it, so its memory is free again afterwards. NULL at the end. 0, -1, or -2 if nobody reads the pipe any more */
int encoder_give(Encoder *e, uint8_t *data) {
  AVFrame *f = NULL;
  int x;
  if (e->said[0]) return -1;
  if (data) {
    f = e->frame;
    int unit = av_pix_fmt_desc_get(e->codec->pix_fmt)->comp[0].depth > 8 ? 2 : 1, w = e->codec->width, h = e->codec->height, size = w * h * 3 / 2 * unit;
    f->width = w; f->height = h; f->format = e->codec->pix_fmt; f->pts = e->next++; f->duration = 1;
    f->color_range = e->codec->color_range; f->color_primaries = e->codec->color_primaries; f->color_trc = e->codec->color_trc; f->colorspace = e->codec->colorspace;
    f->linesize[0] = w * unit; f->linesize[1] = f->linesize[2] = w / 2 * unit;
    f->buf[0] = av_buffer_create(data, size, nothing, NULL, AV_BUFFER_FLAG_READONLY);
    f->data[0] = f->buf[0]->data; f->data[1] = f->data[0] + (size_t)w * h * unit; f->data[2] = f->data[1] + (size_t)w * h / 4 * unit;
  }
  x = avcodec_send_frame(e->codec, f);
  if (f) av_frame_unref(f);
  if (x < 0) return failed(e, "encoding", x);
  while ((x = avcodec_receive_packet(e->codec, e->packet)) >= 0) {
    e->packet->stream_index = 0;
    av_packet_rescale_ts(e->packet, e->codec->time_base, e->stream->time_base);
    if ((x = av_write_frame(e->file, e->packet)) < 0) return failed(e, "writing", x);
    av_packet_unref(e->packet);
  }
  if (x != AVERROR(EAGAIN) && x != AVERROR_EOF) return failed(e, "encoding", x);
  if (!data && (x = av_write_trailer(e->file)) < 0) return failed(e, "writing", x);
  return 0;
}
