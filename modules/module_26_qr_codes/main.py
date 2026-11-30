"""Local plain-text QR to SVG; never opens URLs or signs anything."""
import argparse
import io
import sys

def encode_svg(text):
    if not isinstance(text, str) or not 1 <= len(text.encode("utf-8")) <= 256:
        raise ValueError("text must be 1-256 UTF-8 bytes")
    import qrcode
    from qrcode.image.svg import SvgPathImage
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(text)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(image_factory=SvgPathImage).save(buf)
    return buf.getvalue()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("text", nargs="?", default="CYBRA demo")
    a = p.parse_args()
    try:
        sys.stdout.buffer.write(encode_svg(a.text))
    except ImportError:
        p.exit(2, "QR dependency qrcode is not installed; use the project test environment.\n")

if __name__ == "__main__":
    main()
