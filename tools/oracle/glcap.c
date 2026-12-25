/* glcap: LD_PRELOAD recorder for the reference SDK's GL pipeline.
 *
 * For every draw call it writes to $GLCAP_DIR:
 *   draws.jsonl        one JSON object per draw: program, uniforms, attribs, textures, target
 *   shader_ID.glsl     every shader source
 *   blob_HASH.bin      vertex/index buffers and texture contents, by content hash
 *   out_SEQ.bin        the colour attachment after the draw
 * Nothing is changed in the SDK's own GL state (all touched bindings are put back).
 */
#define _GNU_SOURCE
#define GL_GLEXT_PROTOTYPES
#include <GL/gl.h>
#include <GL/glext.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static pthread_mutex_t mu = PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP;
static const char *dir;
static FILE *js;
static int seq, max_draws = 400, dump_tex = 1;

static void init(void) {
  if (js) return;
  dir = getenv("GLCAP_DIR");
  if (!dir) dir = "/tmp/glcap";
  if (getenv("GLCAP_MAX")) max_draws = atoi(getenv("GLCAP_MAX"));
  if (getenv("GLCAP_NOTEX")) dump_tex = 0;
  mkdir(dir, 0755);
  char p[4096];
  snprintf(p, sizeof p, "%s/draws.jsonl", dir);
  js = fopen(p, "w");
}
#define REAL(ret, name, args) \
  static ret(*real) args;     \
  if (!real) real = dlsym(RTLD_NEXT, #name)

static void put(const char *name, const void *d, size_t n) {
  char p[4096];
  snprintf(p, sizeof p, "%s/%s", dir, name);
  FILE *f = fopen(p, "wb");
  if (f) { fwrite(d, 1, n, f); fclose(f); }
}
static uint64_t blob(const void *d, size_t n) {
  uint64_t h = 1469598103934665603ull ^ n;
  const uint8_t *b = d;
  size_t i = 0;
  for (; i + 8 <= n; i += 8) {
    uint64_t w;
    memcpy(&w, b + i, 8);
    h = (h ^ w) * 0x9E3779B97F4A7C15ull;
    h ^= h >> 29;
  }
  for (; i < n; i++) h = (h ^ b[i]) * 1099511628211ull;
  char nm[64], p[4096];
  snprintf(nm, sizeof nm, "blob_%016lx.bin", h);
  snprintf(p, sizeof p, "%s/%s", dir, nm);
  if (access(p, F_OK)) put(nm, d, n);
  return h;
}
/* read-back format from the internal format */
static void rbfmt(GLint ifmt, GLenum *fmt, GLenum *ty, int *bpp) {
  switch (ifmt) {
    case GL_R8: case GL_RED: case GL_LUMINANCE: case GL_ALPHA: *fmt = GL_RED; *ty = GL_UNSIGNED_BYTE; *bpp = 1; break;
    case GL_RG8: case GL_RG: *fmt = GL_RG; *ty = GL_UNSIGNED_BYTE; *bpp = 2; break;
    case GL_R16: *fmt = GL_RED; *ty = GL_UNSIGNED_SHORT; *bpp = 2; break;
    case GL_RG16: *fmt = GL_RG; *ty = GL_UNSIGNED_SHORT; *bpp = 4; break;
    case GL_R32F: case GL_R16F: *fmt = GL_RED; *ty = GL_FLOAT; *bpp = 4; break;
    case GL_RG32F: case GL_RG16F: *fmt = GL_RG; *ty = GL_FLOAT; *bpp = 8; break;
    case GL_RGB32F: case GL_RGBA32F: case GL_RGBA16F: case GL_RGB16F: case GL_RGB10_A2: case GL_RGBA16:
      *fmt = GL_RGBA; *ty = GL_FLOAT; *bpp = 16; break;
    default: *fmt = GL_RGBA; *ty = GL_UNSIGNED_BYTE; *bpp = 4;
  }
}
static int tysz(GLenum t) {
  switch (t) {
    case GL_FLOAT: case GL_INT: case GL_UNSIGNED_INT: return 4;
    case GL_SHORT: case GL_UNSIGNED_SHORT: case GL_HALF_FLOAT: return 2;
    default: return 1;
  }
}

void glShaderSource(GLuint sh, GLsizei n, const GLchar *const *s, const GLint *len) {
  REAL(void, glShaderSource, (GLuint, GLsizei, const GLchar *const *, const GLint *));
  pthread_mutex_lock(&mu);
  init();
  char nm[64], p[4096];
  snprintf(nm, sizeof nm, "shader_%u.glsl", sh);
  snprintf(p, sizeof p, "%s/%s", dir, nm);
  FILE *f = fopen(p, "w");
  for (int i = 0; f && i < n; i++) fwrite(s[i], 1, len && len[i] >= 0 ? (size_t)len[i] : strlen(s[i]), f);
  if (f) fclose(f);
  pthread_mutex_unlock(&mu);
  real(sh, n, s, len);
}

static struct { GLint pbo, ubo, pal, prow, pskr, pskp; } sv;
static void save_pack(void) {
  glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &sv.pbo);
  glGetIntegerv(GL_PACK_ALIGNMENT, &sv.pal);
  glGetIntegerv(GL_PACK_ROW_LENGTH, &sv.prow);
  glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
  glPixelStorei(GL_PACK_ALIGNMENT, 1);
  glPixelStorei(GL_PACK_ROW_LENGTH, 0);
}
static void rest_pack(void) {
  glBindBuffer(GL_PIXEL_PACK_BUFFER, sv.pbo);
  glPixelStorei(GL_PACK_ALIGNMENT, sv.pal);
  glPixelStorei(GL_PACK_ROW_LENGTH, sv.prow);
}

static void before(const char *mode, GLenum prim, GLint first, GLsizei count, GLenum ity, const void *idx) {
  GLint prog = 0, vp[4], v;
  glGetIntegerv(GL_CURRENT_PROGRAM, &prog);
  glGetIntegerv(GL_VIEWPORT, vp);
  fprintf(js, "{\"seq\":%d,\"tid\":%d,\"call\":\"%s\",\"prim\":%u,\"first\":%d,\"count\":%d,\"prog\":%d,\"viewport\":[%d,%d,%d,%d],",
          seq, (int)gettid(), mode, prim, first, count, prog, vp[0], vp[1], vp[2], vp[3]);
  GLuint sh[8];
  GLsizei ns = 0;
  glGetAttachedShaders(prog, 8, &ns, sh);
  fprintf(js, "\"shaders\":[");
  for (int i = 0; i < ns; i++) {
    glGetShaderiv(sh[i], GL_SHADER_TYPE, &v);
    fprintf(js, "%s[%u,\"%s\"]", i ? "," : "", sh[i], v == GL_VERTEX_SHADER ? "vs" : v == GL_FRAGMENT_SHADER ? "fs" : "other");
  }
  fprintf(js, "],\"state\":{\"blend\":%d,\"cull\":%d,\"depth\":%d,\"scissor\":%d,\"srgb\":%d,\"dither\":%d,\"multisample\":%d}", glIsEnabled(GL_BLEND), glIsEnabled(GL_CULL_FACE),
          glIsEnabled(GL_DEPTH_TEST), glIsEnabled(GL_SCISSOR_TEST), glIsEnabled(GL_FRAMEBUFFER_SRGB), glIsEnabled(GL_DITHER), glIsEnabled(GL_MULTISAMPLE));
  GLint bf[4];
  glGetIntegerv(GL_BLEND_SRC_RGB, bf); glGetIntegerv(GL_BLEND_DST_RGB, bf + 1);
  glGetIntegerv(GL_BLEND_SRC_ALPHA, bf + 2); glGetIntegerv(GL_BLEND_DST_ALPHA, bf + 3);
  fprintf(js, ",\"blendfunc\":[%d,%d,%d,%d]", bf[0], bf[1], bf[2], bf[3]);
  /* indices */
  if (idx || ity) {
    GLint ebo = 0;
    glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &ebo);
    if (ebo) {
      size_t n = (size_t)count * tysz(ity);
      void *b = malloc(n);
      glGetBufferSubData(GL_ELEMENT_ARRAY_BUFFER, (GLintptr)idx, n, b);
      fprintf(js, ",\"index\":{\"type\":%u,\"blob\":\"%016lx\"}", ity, blob(b, n));
      free(b);
    }
  }
  /* attribs */
  GLint na = 0, abuf = 0;
  glGetProgramiv(prog, GL_ACTIVE_ATTRIBUTES, &na);
  glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &abuf);
  fprintf(js, ",\"attribs\":{");
  int c = 0;
  for (int i = 0; i < na; i++) {
    char nm[128]; GLint sz; GLenum ty;
    glGetActiveAttrib(prog, i, sizeof nm, NULL, &sz, &ty, nm);
    GLint loc = glGetAttribLocation(prog, nm);
    if (loc < 0) continue;
    GLint en, asz, aty, st, nrm, buf, bsz = 0; void *off = NULL;
    glGetVertexAttribiv(loc, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &en);
    glGetVertexAttribiv(loc, GL_VERTEX_ATTRIB_ARRAY_SIZE, &asz);
    glGetVertexAttribiv(loc, GL_VERTEX_ATTRIB_ARRAY_TYPE, &aty);
    glGetVertexAttribiv(loc, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &st);
    glGetVertexAttribiv(loc, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &nrm);
    glGetVertexAttribiv(loc, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &buf);
    glGetVertexAttribPointerv(loc, GL_VERTEX_ATTRIB_ARRAY_POINTER, &off);
    fprintf(js, "%s\"%s\":{\"loc\":%d,\"on\":%d,\"size\":%d,\"type\":%d,\"stride\":%d,\"norm\":%d,\"off\":%ld", c++ ? "," : "", nm, loc, en, asz, aty, st, nrm, (long)off);
    if (en && buf) {
      glBindBuffer(GL_ARRAY_BUFFER, buf);
      glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &bsz);
      void *b = malloc(bsz + 1);
      glGetBufferSubData(GL_ARRAY_BUFFER, 0, bsz, b);
      fprintf(js, ",\"bytes\":%d,\"blob\":\"%016lx\"", bsz, blob(b, bsz));
      free(b);
    }
    fprintf(js, "}");
  }
  glBindBuffer(GL_ARRAY_BUFFER, abuf);
  /* uniforms and textures */
  GLint nu = 0, act;
  glGetProgramiv(prog, GL_ACTIVE_UNIFORMS, &nu);
  glGetIntegerv(GL_ACTIVE_TEXTURE, &act);
  fprintf(js, "},\"uniforms\":{");
  save_pack();
  c = 0;
  for (int i = 0; i < nu; i++) {
    char nm[256]; GLint sz; GLenum ty;
    glGetActiveUniform(prog, i, sizeof nm, NULL, &sz, &ty, nm);
    char base[256];
    strcpy(base, nm);
    char *br = strstr(base, "[0]");
    if (br) *br = 0;
    fprintf(js, "%s\"%s\":", c++ ? "," : "", base);
    int comp = 1, isint = 0, tex = 0;
    switch (ty) {
      case GL_FLOAT_VEC2: comp = 2; break; case GL_FLOAT_VEC3: comp = 3; break; case GL_FLOAT_VEC4: comp = 4; break;
      case GL_FLOAT_MAT2: comp = 4; break; case GL_FLOAT_MAT3: comp = 9; break; case GL_FLOAT_MAT4: comp = 16; break;
      case GL_INT: case GL_BOOL: isint = 1; break;
      case GL_SAMPLER_2D: tex = GL_TEXTURE_2D; break;
      case GL_SAMPLER_3D: tex = GL_TEXTURE_3D; break;
      case GL_SAMPLER_CUBE: tex = GL_TEXTURE_CUBE_MAP; break;
      case GL_FLOAT: break;
      default: isint = 1;
    }
    if (tex) {
      GLint unit = 0, id = 0, w = 0, h = 0, d = 0, f = 0, smp = 0, p[4];
      glGetUniformiv(prog, glGetUniformLocation(prog, nm), &unit);
      glActiveTexture(GL_TEXTURE0 + unit);
      glGetIntegerv(tex == GL_TEXTURE_2D ? GL_TEXTURE_BINDING_2D : tex == GL_TEXTURE_3D ? GL_TEXTURE_BINDING_3D : GL_TEXTURE_BINDING_CUBE_MAP, &id);
      glGetIntegerv(GL_SAMPLER_BINDING, &smp);
      GLenum lt = tex == GL_TEXTURE_CUBE_MAP ? GL_TEXTURE_CUBE_MAP_POSITIVE_X : tex;
      glGetTexLevelParameteriv(lt, 0, GL_TEXTURE_WIDTH, &w);
      glGetTexLevelParameteriv(lt, 0, GL_TEXTURE_HEIGHT, &h);
      glGetTexLevelParameteriv(lt, 0, GL_TEXTURE_DEPTH, &d);
      glGetTexLevelParameteriv(lt, 0, GL_TEXTURE_INTERNAL_FORMAT, &f);
      GLenum pn[4] = {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T};
      for (int k = 0; k < 4; k++)
        if (smp) glGetSamplerParameteriv(smp, pn[k], &p[k]); else glGetTexParameteriv(tex, pn[k], &p[k]);
      fprintf(js, "{\"tex\":%d,\"unit\":%d,\"dim\":[%d,%d,%d],\"ifmt\":%d,\"min\":%d,\"mag\":%d,\"wrap\":[%d,%d]", id, unit, w, h, d, f, p[0], p[1], p[2], p[3]);
      if (dump_tex && id && w && tex != GL_TEXTURE_CUBE_MAP) {
        GLenum rf, rt; int bpp;
        rbfmt(f, &rf, &rt, &bpp);
        size_t n = (size_t)w * h * (d ? d : 1) * bpp;
        void *b = malloc(n);
        glGetTexImage(tex, 0, rf, rt, b);
        fprintf(js, ",\"bpp\":%d,\"blob\":\"%016lx\"", bpp, blob(b, n));
        free(b);
      }
      fprintf(js, "}");
      continue;
    }
    fprintf(js, "[");
    for (int k = 0; k < sz; k++) {
      char en[300];
      if (sz > 1) snprintf(en, sizeof en, "%s[%d]", base, k); else strcpy(en, nm);
      GLint loc = glGetUniformLocation(prog, en);
      if (isint) {
        GLint iv[16] = {0};
        if (loc >= 0) glGetUniformiv(prog, loc, iv);
        fprintf(js, "%s%d", k ? "," : "", iv[0]);
      } else {
        GLfloat fv[16] = {0};
        if (loc >= 0) glGetUniformfv(prog, loc, fv);
        for (int q = 0; q < comp; q++) fprintf(js, "%s%.9g", k || q ? "," : "", fv[q]);
      }
    }
    fprintf(js, "]");
  }
  glActiveTexture(act);
  rest_pack();
  fprintf(js, "}");
}
static void after(void) {
  GLint fbo = 0, id = 0, ot = 0, w = 0, h = 0, f = 0, rfb = 0, vp[4];
  glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &fbo);
  if (fbo) glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE, &ot);
  if (fbo && ot) glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &id);
  if (ot == GL_TEXTURE) {
    GLint old;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &old);
    glBindTexture(GL_TEXTURE_2D, id);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &w);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &h);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_INTERNAL_FORMAT, &f);
    glBindTexture(GL_TEXTURE_2D, old);
  } else {
    glGetIntegerv(GL_VIEWPORT, vp);
    w = vp[2]; h = vp[3];
  }
  GLenum rf, rt; int bpp;
  rbfmt(f, &rf, &rt, &bpp);
  size_t n = (size_t)w * h * bpp;
  void *b = calloc(1, n + 16);
  save_pack();
  glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &rfb);
  glBindFramebuffer(GL_READ_FRAMEBUFFER, fbo);
  REAL(void, glReadPixels, (GLint, GLint, GLsizei, GLsizei, GLenum, GLenum, void *));
  real(0, 0, w, h, rf, rt, b);
  glBindFramebuffer(GL_READ_FRAMEBUFFER, rfb);
  rest_pack();
  char nm[64];
  snprintf(nm, sizeof nm, "out_%04d.bin", seq);
  put(nm, b, n);
  free(b);
  fprintf(js, ",\"out\":{\"fbo\":%d,\"objtype\":%d,\"tex\":%d,\"dim\":[%d,%d],\"ifmt\":%d,\"bpp\":%d}}\n", fbo, ot, id, w, h, f, bpp);
  fflush(js);
  while (glGetError()) {}
  seq++;
}
#define WRAP(pre, call)        \
  pthread_mutex_lock(&mu);     \
  init();                      \
  int on = seq < max_draws;    \
  if (on) pre;                 \
  call;                        \
  if (on) after();             \
  pthread_mutex_unlock(&mu)

void glDrawElements(GLenum m, GLsizei n, GLenum t, const void *i) {
  REAL(void, glDrawElements, (GLenum, GLsizei, GLenum, const void *));
  WRAP(before("elements", m, 0, n, t, i), real(m, n, t, i));
}
void glDrawElementsInstanced(GLenum m, GLsizei n, GLenum t, const void *i, GLsizei k) {
  REAL(void, glDrawElementsInstanced, (GLenum, GLsizei, GLenum, const void *, GLsizei));
  WRAP(before("elementsinst", m, 0, n, t, i), real(m, n, t, i, k));
}
void glDrawArrays(GLenum m, GLint f, GLsizei n) {
  REAL(void, glDrawArrays, (GLenum, GLint, GLsizei));
  WRAP(before("arrays", m, f, n, 0, NULL), real(m, f, n));
}
void glDrawArraysInstanced(GLenum m, GLint f, GLsizei n, GLsizei k) {
  REAL(void, glDrawArraysInstanced, (GLenum, GLint, GLsizei, GLsizei));
  WRAP(before("arraysinst", m, f, n, 0, NULL), real(m, f, n, k));
}
