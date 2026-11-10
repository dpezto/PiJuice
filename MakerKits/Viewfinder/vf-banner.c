/* vf-banner: a transparent full-screen Wayland window with one image on it.
 * cage has no layer-shell, so a banner over the camera has to be a second
 * toplevel: cage stacks it on top and blends it on the GPU, and the camera
 * pipeline is left alone (drawing the banner into the frames doubled
 * gst-launch's CPU on the Zero W). The image is drawn once; then it only
 * answers pings until killed.
 *
 * Usage: vf-banner IMAGE.pam X Y   (RGBA PAM; negative X or Y: from the right
 * or bottom edge, -1 flush with it)
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include "xdg-shell-client-protocol.h"

static struct wl_compositor *comp;
static struct wl_shm *shm;
static struct xdg_wm_base *wm;
static struct wl_surface *surf;
static struct wl_buffer *buf;
static unsigned char *img;
static int iw, ih, ix, iy, cw, ch;

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t v)
{
	if (!strcmp(iface, wl_compositor_interface.name))
		comp = wl_registry_bind(r, name, &wl_compositor_interface, 1);
	else if (!strcmp(iface, wl_shm_interface.name))
		shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
	else if (!strcmp(iface, xdg_wm_base_interface.name))
		wm = wl_registry_bind(r, name, &xdg_wm_base_interface, 1);
}
static void global_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener registry_l = { global, global_remove };

static void ping(void *d, struct xdg_wm_base *w, uint32_t serial) { xdg_wm_base_pong(w, serial); }
static const struct xdg_wm_base_listener wm_l = { ping };

static void top_configure(void *d, struct xdg_toplevel *t, int32_t w, int32_t h, struct wl_array *s)
{
	if (w > 0 && h > 0)
		cw = w, ch = h;
}
static void top_close(void *d, struct xdg_toplevel *t) { exit(0); }
static const struct xdg_toplevel_listener top_l = { top_configure, top_close };

/* Transparent w x h buffer with the image at (ix, iy), alpha premultiplied as wl_shm wants. */
static void draw(int w, int h)
{
	int stride = w * 4, size = stride * h;
	int fd = memfd_create("vf-banner", MFD_CLOEXEC);
	if (fd < 0 || ftruncate(fd, size) < 0)
		exit(1);
	uint32_t *px = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (px == MAP_FAILED)
		exit(1);
	memset(px, 0, size);
	int x0 = ix < 0 ? w - iw + ix + 1 : ix, y0 = iy < 0 ? h - ih + iy + 1 : iy;
	for (int y = 0; y < ih; y++)
		for (int x = 0; x < iw; x++) {
			int sx = x0 + x, sy = y0 + y;
			if (sx < 0 || sy < 0 || sx >= w || sy >= h)
				continue;
			const unsigned char *p = img + (y * iw + x) * 4;
			uint32_t a = p[3];
			px[sy * w + sx] = a << 24 | (p[0] * a / 255) << 16 | (p[1] * a / 255) << 8 | p[2] * a / 255;
		}
	munmap(px, size);
	struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, size);
	if (buf)
		wl_buffer_destroy(buf);
	buf = wl_shm_pool_create_buffer(pool, 0, w, h, stride, WL_SHM_FORMAT_ARGB8888);
	wl_shm_pool_destroy(pool);
	close(fd);
}

static void surf_configure(void *d, struct xdg_surface *s, uint32_t serial)
{
	xdg_surface_ack_configure(s, serial);
	draw(cw ? cw : iw, ch ? ch : ih);
	wl_surface_attach(surf, buf, 0, 0);
	wl_surface_damage(surf, 0, 0, INT32_MAX, INT32_MAX);
	wl_surface_commit(surf);
}
static const struct xdg_surface_listener surf_l = { surf_configure };

static void load(const char *path)
{
	FILE *f = fopen(path, "rb");
	char line[80];
	int depth = 0;
	if (!f || !fgets(line, sizeof line, f) || strcmp(line, "P7\n"))
		goto bad;
	while (fgets(line, sizeof line, f) && strcmp(line, "ENDHDR\n")) {
		sscanf(line, "WIDTH %d", &iw);
		sscanf(line, "HEIGHT %d", &ih);
		sscanf(line, "DEPTH %d", &depth);
	}
	if (depth != 4 || iw <= 0 || ih <= 0 || !(img = malloc((size_t)iw * ih * 4)) ||
	    fread(img, 4, (size_t)iw * ih, f) != (size_t)iw * ih)
		goto bad;
	fclose(f);
	return;
bad:
	fprintf(stderr, "vf-banner: %s is not an 8-bit RGBA PAM\n", path);
	exit(1);
}

int main(int argc, char **argv)
{
	if (argc != 4) {
		fprintf(stderr, "usage: vf-banner IMAGE.pam X Y\n");
		return 2;
	}
	load(argv[1]);
	ix = atoi(argv[2]), iy = atoi(argv[3]);
	struct wl_display *dpy = wl_display_connect(NULL);
	if (!dpy)
		return 1;
	struct wl_registry *reg = wl_display_get_registry(dpy);
	wl_registry_add_listener(reg, &registry_l, NULL);
	wl_display_roundtrip(dpy);
	if (!comp || !shm || !wm)
		return 1;
	xdg_wm_base_add_listener(wm, &wm_l, NULL);
	surf = wl_compositor_create_surface(comp);
	struct xdg_surface *xs = xdg_wm_base_get_xdg_surface(wm, surf);
	xdg_surface_add_listener(xs, &surf_l, NULL);
	struct xdg_toplevel *top = xdg_surface_get_toplevel(xs);
	xdg_toplevel_add_listener(top, &top_l, NULL);
	xdg_toplevel_set_app_id(top, "vf-banner");
	wl_surface_commit(surf);
	while (wl_display_dispatch(dpy) != -1)
		;
	return 0;
}
