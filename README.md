# 3proxy + V2Ray trong 1 Docker — đổi IP ra ngoài, web đổi server, bot báo lưu lượng 10 phút/lần

```
Người dùng --(3128 HTTP / 1080 SOCKS5)--> 3proxy --(socks 127.0.0.1:10808)--> V2Ray --> Internet bằng IP của server V2Ray
```

Một container duy nhất chạy cả 3 thứ: **3proxy**, **V2Ray**, **web quản lý + bot Telegram**.
Đổi server trên web là IP ra ngoài đổi theo ngay, không cần sửa file hay restart tay.

## Nó làm gì

- **3proxy**: HTTP proxy cổng `3128`, SOCKS5 cổng `1080`, đăng nhập bằng `PROXY_LOGIN` / `PROXY_PASSWORD` (mặc định user `duyoka`, như gói 3proxy trước của bạn).
- **V2Ray**: chạy client trong container, nhận lưu lượng từ 3proxy qua SOCKS nội bộ `127.0.0.1:10808`, đi ra ngoài bằng IP của server V2Ray đang chọn. Hỗ trợ link `vmess://`, `vless://`, `trojan://`, `ss://` (kể cả VLESS TLS/Reality, WS/gRPC/TCP).
- **Web đổi server** ở cổng `8080`: xem IP VPS / IP ra ngoài, lưu lượng hôm nay, danh sách server, bấm **Đổi sang** là xong. Thêm server bằng cách dán link, hoặc nhập link subscription để tải cả list về. Có nút **Dùng V2Ray / Đi thẳng IP VPS** để về IP gốc khi cần.
- **Bot Telegram báo lưu lượng mỗi 10 phút** (`NOTIFY_INTERVAL=600`): upload / download 10 phút qua, tổng hôm nay, tổng cộng, kèm tên server + IP ra ngoài hiện tại. Đổi server trên web thì bot cũng nhắn 1 tin báo IP mới.

## 1. Chuẩn bị

Cần có sẵn 1 server V2Ray (VMess / VLESS / Trojan / Shadowsocks) — link của nhà cung cấp hoặc tự dựng. **Đừng gửi link server qua chat**, dán thẳng vào web sau khi chạy.

Trên máy chạy Docker (VPS / PC Linux):

```bash
git clone <repo-nay> 3proxy-v2ray   # hoặc giải nén gói tar.gz
cd 3proxy-v2ray
cp .env.example .env
nano .env
```

Điền trong `.env`:

| Biến | Bắt buộc | Ghi chú |
|---|---|---|
| `PROXY_PASSWORD` | có | Mật khẩu proxy 3128/1080 |
| `BOT_TOKEN` | không | Token bot ở `@BotFather` (để trống thì chỉ ghi log, không gửi Telegram) |
| `CHAT_ID` | không | ID chat, lấy ở `@userinfobot` (nhóm thì số âm) |
| `WEB_PASSWORD` | nên đặt | Mật khẩu web, user đăng nhập là `admin` |
| `WEB_PORT` | không | Mặc định `8080` |
| `NOTIFY_INTERVAL` | không | Mặc định `600` giây = 10 phút |
| `SUB_URL` | không | Link subscription V2Ray, tự tải lúc khởi động |

## 2. Chạy

```bash
# Nếu trước đó có container 3proxy cũ chiếm cổng 3128/1080 thì xóa trước (lỗi đã gặp 03/12):
docker rm -f 3proxy

docker compose up -d --build
docker compose logs -f
```

Chạy xong sẽ thấy `Da san sang: 3proxy 3128/1080 -> V2Ray -> IP server.` và Telegram nhận tin `✅ 3proxy + V2Ray da khoi dong` (nếu đã đặt token).

```bash
# Kiểm tra
docker ps | grep 3proxy-v2ray
curl -s http://127.0.0.1:8080/api/status   # (chưa đặt WEB_PASSWORD mới xem được không cần auth)
```

## 3. Dùng web đổi server

Mở `http://<IP-VPS>:8080`, đăng nhập `admin` / `WEB_PASSWORD`:

1. **Thêm server**: dán link `vless://...` / `vmess://...` / `trojan://...` / `ss://...` vào ô, bấm **Thêm server**. Server đầu tiên thêm vào sẽ tự thành server đang chạy.
2. **Đổi server**: bấm **Đổi sang** ở server muốn dùng. App ghi lại config V2Ray, kiểm tra config (`v2ray test`), restart V2Ray + 3proxy, rồi kiểm tra IP ra ngoài qua proxy và báo lên Telegram.
3. **Subscription**: dán link sub vào ô rồi bấm **Cập nhật từ subscription** (hoặc đặt `SUB_URL` trong `.env` để tự tải lúc khởi động).
4. **Test**: nút **Test** chỉ kiểm tra kết nối TCP tới server (mở cổng không), không chứng minh V2Ray chạy đúng — muốn chắc thì đổi sang rồi xem **IP ra ngoài** có đổi không.
5. **Đi thẳng**: nút **Dùng V2Ray (đi thẳng IP VPS)** để tắt V2Ray, proxy đi bằng IP VPS gốc. Bấm lại vào 1 server để bật V2Ray trở lại.
6. **Gửi báo cáo ngay**: nút **Gửi báo cáo Telegram ngay** để test bot, khỏi chờ 10 phút.

## 4. Dùng proxy

```
HTTP Proxy:  <IP-VPS>:3128   (user duyoka / mật khẩu trong .env)
SOCKS5:      <IP-VPS>:1080   (cùng tài khoản)
```

Test IP ra ngoài có đúng IP server V2Ray không:

```bash
curl -x http://duyoka:'MAT-KHAU'@127.0.0.1:3128 https://api.ipify.org
curl -s http://<IP-VPS>:8080/api/status | python3 -m json.tool   # xem ip_exit
```

## 5. Tin nhắn Telegram mẫu (mỗi 10 phút)

```
📊 Luu luong 3proxy - 10 phut qua

🖥 Server V2Ray: SG-1
🌐 IP ra ngoai: 5.6.7.8
🌐 IP VPS: 103.x.x.x

⬆️ Upload 10p qua: 12.40 MB
⬇️ Download 10p qua: 148.20 MB
📦 Tong 10p qua: 160.60 MB
📅 Hom nay: 1.20 GB
📊 Tong cong: 3.40 GB

🔌 HTTP: 3128 | 🧦 SOCKS5: 1080 | 👤 duyoka
🕒 17:50 07/12/2026
```

Lưu lượng đếm từ **log 3proxy** (2 số cuối mỗi dòng log là byte vào/ra). Nếu log không đọc được thì tự đổi sang đếm qua interface mạng của container — vẫn là lưu lượng thật chạy qua, chỉ không tách riêng từng user được. Số liệu lưu trong `data/traffic.json` nên restart container không mất.

## 6. Dữ liệu lưu ở đâu

Thư mục `data/` (mount vào container):

```
data/
  servers.json     # danh sách server V2Ray (do web ghi)
  state.json       # server đang chạy + chế độ v2ray/direct
  traffic.json     # số liệu lưu lượng tích lũy
  3proxy.conf      # config 3proxy tự sinh (đừng sửa tay, web ghi đè)
  v2ray/config.json
  logs/3proxy.log  # log 3proxy, dùng để đếm lưu lượng
  logs/v2ray-*.log
```

Muốn chép sẵn server từ trước: copy `servers.example.json` thành `data/servers.json` rồi sửa địa chỉ/UUID thật, sau đó `docker compose up -d`.

## 7. Lỗi hay gặp

- `port is already allocated` / container trùng tên → container `3proxy` cũ còn chạy: `docker rm -f 3proxy` rồi chạy lại.
- Web đổi server báo lỗi, IP ra ngoài không đổi → link server sai / hết hạn / server chặn. Bấm **Test** xem có nối TCP được không, thử server khác, xem log: `docker compose logs -f` (dòng `Config V2Ray sai` hoặc `V2Ray thoat ngay`).
- Không nhận tin Telegram → kiểm tra đã `/start` với bot chưa, `CHAT_ID` đúng chưa; bấm **Gửi báo cáo Telegram ngay** trên web để test; xem log container.
- Đổi server xong proxy chậm vài giây → bình thường, V2Ray đang bắt tay lại với server mới.
- `v2ray test` báo lỗi Reality/TLS → kiểm tra `sni`, `pbk`, `fp` trong link; Reality bắt buộc có `pbk`.

## 8. Bảo mật

- File `.env` chứa mật khẩu + token, **đừng up lên GitHub, đừng gửi qua chat**. Đã có `.gitignore` chặn sẵn.
- Link V2Ray chứa UUID/mật khẩu — chỉ dán vào web, đừng gửi qua chat hay Telegram.
- Đặt `WEB_PASSWORD` vì web mở cổng 8080. Không đặt thì ai cũng mở được web và đổi server của bạn.
- Muốn đổi mật khẩu proxy: sửa `PROXY_PASSWORD` trong `.env` rồi `docker compose up -d --build` (3proxy đọc lại config lúc restart).
- Dừng hẳn: `docker compose down`
