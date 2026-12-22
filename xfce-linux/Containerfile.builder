# ISO assembly builder image (Debian-based)
#
# Used by: just iso-sd-boot xfce-linux
#
# Contains xorriso, mksquashfs, dosfstools, mtools, and build-iso.sh.
FROM debian:sid@sha256:b0f6e1fc2c96ae35458c7cb139100f2453c68977d8962bf7d25b0ab06dea6225

RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        xorriso \
        isomd5sum \
        squashfs-tools \
        dosfstools \
        mtools \
    && rm -rf /var/lib/apt/lists/*

COPY src/build-iso.sh /build-iso.sh
RUN chmod +x /build-iso.sh

ENTRYPOINT ["/build-iso.sh"]
