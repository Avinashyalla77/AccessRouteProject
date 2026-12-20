import qrcode
import qrcode.image.svg
import os

ip = "10.229.217.132"
port = "8080"
url = f"http://{ip}:{port}/user.html"
local_url = f"http://localhost:{port}/user.html"

out_dir = r"C:\Users\valib\.gemini\antigravity\scratch\accessroute"
os.makedirs(out_dir, exist_ok=True)

# 1. High-Resolution PNG for LAN / Mobile Wi-Fi
qr = qrcode.QRCode(
    version=1,
    error_correction=qrcode.constants.ERROR_CORRECT_M,
    box_size=12,
    border=3,
)
qr.add_data(url)
qr.make(fit=True)
img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF")
img_path = os.path.join(out_dir, "accessroute_user_qr.png")
img.save(img_path)
print("Saved PNG to", img_path)

# 2. Scalable Vector Graphic (SVG)
factory = qrcode.image.svg.SvgImage
svg_img = qrcode.make(url, image_factory=factory)
svg_path = os.path.join(out_dir, "accessroute_user_qr.svg")
svg_img.save(svg_path)
print("Saved SVG to", svg_path)

# 3. Localhost QR code
qr_local = qrcode.QRCode(
    version=1,
    error_correction=qrcode.constants.ERROR_CORRECT_M,
    box_size=12,
    border=3,
)
qr_local.add_data(local_url)
qr_local.make(fit=True)
img_local = qr_local.make_image(fill_color="#0F172A", back_color="#FFFFFF")
img_local_path = os.path.join(out_dir, "accessroute_localhost_qr.png")
img_local.save(img_local_path)
print("Saved Localhost PNG to", img_local_path)

# Also copy PNG to conversation artifact directory so it can be previewed directly
artifact_dir = r"C:\Users\valib\.gemini\antigravity\brain\81336f24-a9e0-4e2f-9a4c-954f69d0d06f"
if os.path.exists(artifact_dir):
    artifact_img = os.path.join(artifact_dir, "accessroute_user_qr.png")
    img.save(artifact_img)
    print("Saved to artifact dir:", artifact_img)
