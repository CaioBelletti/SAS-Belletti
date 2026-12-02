FROM postgres:18-alpine
RUN apk add --no-cache aws-cli
COPY backup.sh verify.sh /
RUN chmod +x /backup.sh /verify.sh
ENTRYPOINT []
CMD ["sh","-c","case \"${MODE:-backup}\" in verify) exec /verify.sh ;; ensaio) exec /backup.sh --ensaiar ;; *) exec /backup.sh ;; esac"]
