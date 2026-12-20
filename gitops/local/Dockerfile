FROM alpine:3.23
RUN apk add --no-cache git git-daemon busybox-extras \
    && test -x /usr/libexec/git-core/git-http-backend \
    && mkdir -p /srv/cgi-bin \
    && printf '%s\n' '#!/bin/sh' 'export GIT_PROJECT_ROOT=/data GIT_HTTP_EXPORT_ALL=1' 'exec git http-backend' > /srv/cgi-bin/git \
    && chmod 755 /srv/cgi-bin/git
USER 10001:10001
ENV HOME=/tmp
CMD ["httpd","-f","-p","8080","-h","/srv"]
