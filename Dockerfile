# 3proxy + V2Ray + Web đổi server + Bot Telegram báo lưu lượng 10 phút/lần
# Chỉ dùng Python stdlib cho phần web/bot, không cần pip install gì thêm.
FROM python:3.12-slim-bookworm

ARG V2RAY_VERSION=5.38.0
ARG THREEPROXY_VERSION=0.9.5
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates unzip procps iproute2 build-essential \
 && rm -rf /var/lib/apt/lists/*

# 3proxy: build từ source (bản Debian không có sẵn gói ổn định)
RUN curl -fsSL "https://github.com/3proxy/3proxy/archive/refs/tags/${THREEPROXY_VERSION}.tar.gz" -o /tmp/3proxy.tar.gz \
 && tar -xzf /tmp/3proxy.tar.gz -C /tmp \
 && cd "/tmp/3proxy-${THREEPROXY_VERSION}" && make -f Makefile.Linux \
 && cp bin/3proxy /usr/local/bin/3proxy && chmod +x /usr/local/bin/3proxy \
 && cd / && rm -rf "/tmp/3proxy-${THREEPROXY_VERSION}" /tmp/3proxy.tar.gz

# V2Ray (v2fly): chỉ lấy binary + file geoip/geosite
RUN curl -fsSL "https://github.com/v2fly/v2ray-core/releases/download/v${V2RAY_VERSION}/v2ray-linux-64.zip" -o /tmp/v2ray.zip \
 && mkdir -p /tmp/v2ray && unzip -q /tmp/v2ray.zip -d /tmp/v2ray \
 && cp /tmp/v2ray/v2ray /usr/local/bin/v2ray && chmod +x /usr/local/bin/v2ray \
 && mkdir -p /usr/local/share/v2ray \
 && cp /tmp/v2ray/geoip.dat /tmp/v2ray/geosite.dat /usr/local/share/v2ray/ 2>/dev/null || true \
 && rm -rf /tmp/v2ray /tmp/v2ray.zip

WORKDIR /app
COPY app/ ./app/
COPY tests/ ./tests/
RUN python3 -m py_compile app/*.py tests/*.py
RUN mkdir -p /data/logs /data/v2ray

EXPOSE 3128 1080 8080
CMD ["python3", "app/main.py"]
