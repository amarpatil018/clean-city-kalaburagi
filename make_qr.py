import qrcode

url = "http://192.168.1.42:5000"  # Replace 192.168.1.42 with your actual IPv4 address

img = qrcode.make(url)
img.save("clean_city_qr.png")
print("Saved clean_city_qr.png ->", url)
