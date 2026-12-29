/* SPDX-License-Identifier: GPL-2.0-or-later
 * The few HIDAPI calls that raphnetraw uses, done with Linux's own hidraw (see hidraw.c), so nothing has to be installed. */
#ifndef TPAK_HIDAPI_H
#define TPAK_HIDAPI_H
#include <stddef.h>
#include <wchar.h>

typedef struct hid_device_ hid_device;

struct hid_device_info {
	char *path;
	unsigned short vendor_id, product_id;
	wchar_t *serial_number, *product_string;
	int interface_number;
	struct hid_device_info *next;
};

int hid_init(void);
int hid_exit(void);
struct hid_device_info *hid_enumerate(unsigned short vendor_id, unsigned short product_id);
void hid_free_enumeration(struct hid_device_info *devs);
hid_device *hid_open_path(const char *path);
void hid_close(hid_device *dev);
int hid_send_feature_report(hid_device *dev, const unsigned char *data, size_t length);
int hid_get_feature_report(hid_device *dev, unsigned char *data, size_t length);
const wchar_t *hid_error(hid_device *dev);
#endif
