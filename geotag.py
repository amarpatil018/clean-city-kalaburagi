from datetime import datetime, timedelta, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, ExifTags

IST = timezone(timedelta(hours=5, minutes=30))
GPS_INFO_TAG = 34853


def _to_float(value):
    if isinstance(value, tuple):
        return float(value[0]) / float(value[1])
    return float(value)


def _dms_to_decimal(dms, ref):
    deg = _to_float(dms[0])
    minutes = _to_float(dms[1])
    seconds = _to_float(dms[2])
    decimal = deg + minutes / 60.0 + seconds / 3600.0
    if ref in ("S", "W", b"S", b"W"):
        decimal = -decimal
    return round(decimal, 6)


def extract_exif_gps(file_stream):
    """Return (lat, lng) tuple if EXIF GPS tags exist, else None."""
    try:
        file_stream.seek(0)
        with Image.open(file_stream) as img:
            exif = img.getexif()
            if not exif:
                return None
            gps_ifd = exif.get_ifd(GPS_INFO_TAG)
            if not gps_ifd:
                return None

            gps = {
                ExifTags.GPSTAGS.get(tag, tag): val
                for tag, val in gps_ifd.items()
            }
            if (
                "GPSLatitude" in gps
                and "GPSLatitudeRef" in gps
                and "GPSLongitude" in gps
                and "GPSLongitudeRef" in gps
            ):
                lat = _dms_to_decimal(gps["GPSLatitude"], gps["GPSLatitudeRef"])
                lng = _dms_to_decimal(gps["GPSLongitude"], gps["GPSLongitudeRef"])
                return lat, lng
    except Exception:
        return None
    finally:
        file_stream.seek(0)
    return None


def stamp_geotag_watermark(
    image_path: Path, lat: float, lng: float, ward: str = "", address: str = ""
):
    """Burn a high-contrast GPS & timestamp bar onto the bottom of the saved image."""
    timestamp = datetime.now(IST).strftime("%d %b %Y · %H:%M IST")
    lat_dir = "N" if lat >= 0 else "S"
    lng_dir = "E" if lng >= 0 else "W"
    coord_text = f"{abs(lat):.6f}° {lat_dir}, {abs(lng):.6f}° {lng_dir}"
    place_text = " · ".join(part for part in (ward, address) if part) or "Kalaburagi"

    with Image.open(image_path) as raw:
        img = ImageOps.exif_transpose(raw).convert("RGBA")

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    bar_height = max(68, int(img.height * 0.14))
    y_top = img.height - bar_height
    draw.rectangle([(0, y_top), (img.width, img.height)], fill=(24, 29, 26, 215))

    font = ImageFont.load_default()
    draw.text((16, y_top + 12), place_text[:72], fill=(255, 255, 255, 255), font=font)
    draw.text(
        (16, y_top + 34),
        f"{coord_text}   |   {timestamp}",
        fill=(202, 234, 214, 255),
        font=font,
    )

    stamped = Image.alpha_composite(img, overlay).convert("RGB")
    stamped.save(image_path, format="JPEG", quality=90)