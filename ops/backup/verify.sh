#!/bin/sh
# Restaura em um cluster descartável, com socket privado e sem porta de rede.
set -eu
: "${BUCKET:?}" "${ENDPOINT:?}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-auto}"
KEY="${1:-}"
EXPECTED="${2:-}"
if [ -z "$KEY" ]; then
    KEYS=$(aws --endpoint-url "$ENDPOINT" s3 ls "s3://$BUCKET/pg/")
    KEY=$(printf '%s\n' "$KEYS" | awk '{print $4}' | grep -E '^(pg/)?homologacao-.*\.dump$' | sort | tail -1)
fi
case "$KEY" in
    pg/homologacao-*.dump) ;;
    homologacao-*.dump) KEY="pg/$KEY" ;;
    *) echo "Nenhum dump de homologação selecionado." >&2; exit 1 ;;
esac

WORK=$(mktemp -d /tmp/belletti-restore.XXXXXXXX)
PGDATA="$WORK/data"
SOCKET="$WORK/socket"
PGPORT=55491
STARTED=0

as_postgres() {
    if [ "$(id -u)" -eq 0 ]; then
        su -s /bin/sh -c "$1" postgres
    else
        sh -c "$1"
    fi
}

cleanup() {
    if [ "$STARTED" = 1 ]; then
        as_postgres "pg_ctl -D '$PGDATA' -m fast -w stop >/dev/null" || true
    fi
    rm -rf "$WORK"
}

trap cleanup 0
trap 'exit 1' HUP INT TERM
mkdir "$SOCKET"
if [ "$(id -u)" -eq 0 ]; then chown postgres "$WORK" "$SOCKET"; fi

aws --endpoint-url "$ENDPOINT" s3 cp "s3://$BUCKET/$KEY" "$WORK/snapshot.dump" --only-show-errors
HASH=$(sha256sum "$WORK/snapshot.dump" | cut -d' ' -f1)
if [ -n "$EXPECTED" ] && [ "$HASH" != "$EXPECTED" ]; then
    echo "O checksum do dump baixado diverge do arquivo enviado." >&2
    exit 1
fi

as_postgres "initdb -D '$PGDATA' -U verify --auth=trust >/dev/null"
as_postgres "pg_ctl -D '$PGDATA' -o '-c listen_addresses= -c unix_socket_directories=$SOCKET -p $PGPORT' -w start >/dev/null"
STARTED=1
createdb -h "$SOCKET" -p "$PGPORT" -U verify restoretest
pg_restore -h "$SOCKET" -p "$PGPORT" -U verify -d restoretest --no-owner --no-privileges --exit-on-error "$WORK/snapshot.dump"

sql() {
    psql -h "$SOCKET" -p "$PGPORT" -U verify -d restoretest --no-psqlrc -At -v ON_ERROR_STOP=1 -c "$1"
}

TABLES=$(sql "select count(*) from information_schema.tables where table_schema='public' and table_type='BASE TABLE'")
[ "$TABLES" -gt 0 ]
for T in django_migrations auth_user catalogo_produto cozinha_prato cozinha_promocaocardapio vendas_venda; do
    N=$(sql "select count(*) from $T")
    echo "RESTORE_TABLE tabela=$T registros=$N"
done
MEDIA=$(sql "select to_regclass('public.core_imagempersistente') is not null")
if [ "$MEDIA" = "t" ]; then
    BAD=$(sql "select count(*) from core_imagempersistente where octet_length(conteudo) <> tamanho or encode(sha256(conteudo), 'hex') <> sha256")
    [ "$BAD" -eq 0 ] || { echo "Falha de integridade nas imagens restauradas." >&2; exit 1; }
    FILES=$(sql "select count(*) from core_imagempersistente")
    BYTES=$(sql "select coalesce(sum(tamanho), 0) from core_imagempersistente")
    MISSING=$(sql "with refs as (select imagem as caminho from catalogo_produto union select foto from cozinha_prato union select imagem from cozinha_promocaocardapio) select count(*) from refs where caminho <> '' and not exists (select 1 from core_imagempersistente i where i.caminho=refs.caminho)")
    echo "RESTORE_MEDIA arquivos=$FILES bytes=$BYTES referencias_sem_copia=$MISSING"
    if [ -n "$EXPECTED" ] && [ "$MISSING" -ne 0 ]; then
        echo "O backup restaurado contém referências de imagens sem cópia." >&2
        exit 1
    fi
else
    if [ -n "$EXPECTED" ]; then
        echo "O esquema de mídia persistente deve estar presente no backup de ensaio." >&2
        exit 1
    fi
    echo "RESTORE_MEDIA esquema_anterior=1"
fi
echo "RESTORE_OK arquivo=$KEY sha256=$HASH tabelas=$TABLES"
