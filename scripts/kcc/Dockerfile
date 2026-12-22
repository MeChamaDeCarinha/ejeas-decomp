# So o Wine, para rodar as ferramentas Kalimba (programas de Windows). Nao contem nada da Qualcomm.
FROM debian:bookworm-slim
RUN dpkg --add-architecture i386 && apt-get update \
 && apt-get install -y --no-install-recommends wine wine32:i386 wine64 && rm -rf /var/lib/apt/lists/*
ENV WINEDEBUG=-all HOME=/tmp/h WINEPREFIX=/tmp/h/w
