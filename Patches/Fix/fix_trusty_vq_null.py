#!/usr/bin/env python3
"""Guard check_all_vqs() against vq == NULL.

Boot trace from the device (pstore console-ramoops), 1.049s:

    pc : vring_interrupt+0xc/0xb4
    lr : trusty_task_chk+0x120/0x134
    x1 : 0000000000000000
    Unable to handle kernel NULL pointer dereference at virtual address 00000050

trusty_task_chk() starts its loop with task_num already >= 1, so it calls
check_all_vqs() immediately. tvdev->vrings[i].vq is only populated later by
vring_new_virtqueue() from the virtio driver's probe path, so the early pass
walks entries whose vq is still NULL and vring_interrupt() dereferences it.
Upstream avoids this by driving the check from a workqueue after a TEE call
returns; the MTK gz-trusty port turned it into a polling kthread.

Skipping a not-yet-created queue is safe: no queue means no message can have
been placed on it, so there is nothing to check. Once probe completes the
following passes pick the queue up normally.
"""
import os
import sys

REL = "drivers/misc/mediatek/geniezone/gz-trusty/trusty-virtio.c"

OLD = """\tlist_for_each_entry(tvdev, &tctx->vdev_list, node) {
\t\tfor (i = 0; i < tvdev->vring_num; i++) {
\t\t\t/* vq->vq.callback(&vq->vq);  trusty_virtio_notify */
\t\t\tvring_interrupt(0, tvdev->vrings[i].vq);
\t\t}
\t}"""

NEW = """\tlist_for_each_entry(tvdev, &tctx->vdev_list, node) {
\t\tfor (i = 0; i < tvdev->vring_num; i++) {
\t\t\t/* The vq is created by vring_new_virtqueue() in the virtio
\t\t\t * driver probe path, which may not have run yet when this
\t\t\t * kthread makes its first pass. vring_interrupt(0, NULL)
\t\t\t * faults at NULL+0x50 and mrdump resets the board, so skip
\t\t\t * queues that are not ready. A missing queue cannot hold a
\t\t\t * pending message, hence nothing is lost by skipping it.
\t\t\t */
\t\t\tif (unlikely(!tvdev->vrings[i].vq))
\t\t\t\tcontinue;
\t\t\t/* vq->vq.callback(&vq->vq);  trusty_virtio_notify */
\t\t\tvring_interrupt(0, tvdev->vrings[i].vq);
\t\t}
\t}"""

MARK = "vring_interrupt(0, NULL)"


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, REL)
    if not os.path.exists(path):
        print("  [skip] %s not found" % REL)
        return 1

    txt = open(path, encoding="utf-8", errors="surrogateescape").read()

    if MARK in txt:
        print("  [ok] %s: NULL guard already present" % REL)
        return 0

    if OLD not in txt:
        print("  [fail] %s: check_all_vqs pattern not found" % REL)
        return 2

    txt = txt.replace(OLD, NEW, 1)
    open(path, "w", encoding="utf-8", errors="surrogateescape", newline="").write(txt)
    print("  [fix] %s: check_all_vqs() skips NULL vq" % REL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
