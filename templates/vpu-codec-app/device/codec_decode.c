// App-owned example: calls the vendor SDK directly, with no VPP codec wrapper.
#include <arpa/inet.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "hb_media_codec.h"

static int check(int rc, const char* op) {
  if (rc) fprintf(stderr, "%s failed: %d\n", op, rc);
  return rc;
}
int main(void) {
  setbuf(stdout, NULL);
  media_codec_context_t context = {0};
  int initialized = 0, started = 0, failed = 0, frames = 0;
  unsigned width = 0, height = 0;
  uint64_t checksum = 0;
  if (check(hb_mm_mc_get_default_context(MEDIA_CODEC_ID_H265, 0, &context), "defaults")) return 2;
  if (check(hb_mm_mc_initialize(&context), "initialize")) return 2;
  initialized = 1;
  context.video_dec_params.feed_mode = MC_FEEDING_MODE_FRAME_SIZE;
  context.video_dec_params.pix_fmt = MC_PIXEL_FORMAT_NV12;
  context.video_dec_params.bitstream_buf_size = 2 * 1024 * 1024;
  context.video_dec_params.bitstream_buf_count = 3;
  context.video_dec_params.frame_buf_count = 5;
  if (check(hb_mm_mc_configure(&context), "configure")) { failed=1; goto done; }
  mc_av_codec_startup_params_t startup = {0};
  if (check(hb_mm_mc_start(&context, &startup), "start")) { failed=1; goto done; }
  started = 1;
  for (;;) {
    uint32_t wire = 0;
    if (fread(&wire, 1, 4, stdin) != 4) break;
    uint32_t size = ntohl(wire);
    if (size == 0 || size > 2 * 1024 * 1024) { failed=1; break; }
    media_codec_buffer_t input = {0};
    if (check(hb_mm_mc_dequeue_input_buffer(&context,&input,3000),"dequeue_input")) { failed=1; break; }
    if (input.vstream_buf.size < size || fread(input.vstream_buf.vir_ptr,1,size,stdin) != size) { failed=1; break; }
    input.vstream_buf.size = size;
    if (check(hb_mm_mc_queue_input_buffer(&context,&input,100),"queue_input")) { failed=1; break; }
    media_codec_buffer_t output = {0};
    media_codec_output_buffer_info_t info = {0};
    int rc = hb_mm_mc_dequeue_output_buffer(&context,&output,&info,150);
    if (rc == 0) {
      if (output.vframe_buf.vir_ptr[0] && output.vframe_buf.size &&
          output.vframe_buf.width > 0 && output.vframe_buf.height > 0) {
        ++frames;
        width=output.vframe_buf.width; height=output.vframe_buf.height;
        // Touch decoded luma to prove the output is accessible in the sandbox.
        for (unsigned i=0;i<output.vframe_buf.size;i+=4096)
          checksum=checksum*33+output.vframe_buf.vir_ptr[0][i];
      }
      if (check(hb_mm_mc_queue_output_buffer(&context,&output,100),"queue_output")) { failed=1; break; }
    }
  }
done:
  if (started) check(hb_mm_mc_stop(&context),"stop");
  if (initialized) check(hb_mm_mc_release(&context),"release");
  printf("{\"decoded_frames\":%d,\"width\":%u,\"height\":%u,\"luma_checksum\":%llu,\"failed\":%s}\n",
      frames,width,height,(unsigned long long)checksum,failed?"true":"false");
  return failed || frames < 10 ? 1 : 0;
}
