/* SPDX-License-Identifier: GPL-2.0-or-later
 * Finds raphnet adapters in /sys/class/hidraw and talks to them, in the order the app counts them in (realpak.py). */
#include <errno.h>
#include <fcntl.h>
#include <linux/hidraw.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include "hidapi.h"

#define MAX_NODES 256

struct hid_device_ { int fd; };

int hid_init(void) { return 0; }
int hid_exit(void) { return 0; }

static wchar_t *wide(const char *text)
{
	size_t i, n = strlen(text);
	wchar_t *out = calloc(n + 1, sizeof(wchar_t));

	for (i = 0; out && i < n; i++)
		out[i] = (unsigned char)text[i] < 128 ? text[i] : '?';
	return out;
}

struct hid_device_info *hid_enumerate(unsigned short vendor_id, unsigned short product_id)
{
	struct hid_device_info *first = NULL, **last = &first;
	int node;

	for (node = 0; node < MAX_NODES; node++) {
		char path[96], line[256], name[128] = "", serial[128] = "";
		unsigned int bus, vid = 0, pid = 0, interface = 0;
		struct hid_device_info *dev;
		FILE *f;

		snprintf(path, sizeof(path), "/sys/class/hidraw/hidraw%d/device/uevent", node);
		if (!(f = fopen(path, "r")))
			continue;
		while (fgets(line, sizeof(line), f)) {
			line[strcspn(line, "\r\n")] = 0;
			sscanf(line, "HID_ID=%x:%x:%x", &bus, &vid, &pid);
			sscanf(line, "HID_NAME=%127[^\n]", name);
			sscanf(line, "HID_UNIQ=%127[^\n]", serial);
		}
		fclose(f);
		if (vid != vendor_id || (product_id && pid != product_id))
			continue;
		snprintf(path, sizeof(path), "/sys/class/hidraw/hidraw%d/device/../bInterfaceNumber", node);
		if ((f = fopen(path, "r"))) {
			if (fscanf(f, "%x", &interface) != 1)
				interface = 0;
			fclose(f);
		}
		if (!(dev = calloc(1, sizeof(*dev))))
			break;
		snprintf(path, sizeof(path), "/dev/hidraw%d", node);
		dev->path = strdup(path);
		dev->vendor_id = vid;
		dev->product_id = pid;
		dev->product_string = wide(name);
		dev->serial_number = wide(serial);
		dev->interface_number = interface;
		*last = dev;
		last = &dev->next;
	}
	return first;
}

void hid_free_enumeration(struct hid_device_info *devs)
{
	while (devs) {
		struct hid_device_info *next = devs->next;

		free(devs->path);
		free(devs->product_string);
		free(devs->serial_number);
		free(devs);
		devs = next;
	}
}

hid_device *hid_open_path(const char *path)
{
	hid_device *dev;
	int fd = open(path, O_RDWR | O_CLOEXEC);

	if (fd < 0)
		return NULL;
	if (!(dev = malloc(sizeof(*dev)))) {
		close(fd);
		return NULL;
	}
	dev->fd = fd;
	return dev;
}

void hid_close(hid_device *dev)
{
	if (dev) {
		close(dev->fd);
		free(dev);
	}
}

int hid_send_feature_report(hid_device *dev, const unsigned char *data, size_t length)
{
	return ioctl(dev->fd, HIDIOCSFEATURE(length), data);
}

int hid_get_feature_report(hid_device *dev, unsigned char *data, size_t length)
{
	return ioctl(dev->fd, HIDIOCGFEATURE(length), data);
}

const wchar_t *hid_error(hid_device *dev)
{
	(void)dev;
	return errno == ENODEV ? L"it was unplugged" : L"the adapter didn't take it";
}
