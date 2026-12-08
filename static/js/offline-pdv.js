// Catálogo, estoque e fila do PDV ficam no IndexedDB do navegador.
const DB_NOME = 'belletti_pdv_offline';
const DB_VERSAO = 2;
const CACHE_FEIRA = 'belletti-pdv-feira-v1';
const PAGINA_FEIRA = '/pdv/?feira=1';
const operadorOffline = Number(document.getElementById('modoFeira')?.dataset.operador);
const dinheiroFeira = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

function abrirBancoOffline() {
    return new Promise((resolve, reject) => {
        const req = indexedDB.open(DB_NOME, DB_VERSAO);
        req.onupgradeneeded = evento => {
            const db = req.result;
            const migracao = req.transaction;
            if (evento.oldVersion === 0) {
                db.createObjectStore('produtos', { keyPath: 'id' });
                db.createObjectStore('vendas_pendentes', { keyPath: 'uuid_offline' });
            }
            db.createObjectStore('vendas_resultados', { keyPath: 'uuid_offline' });
            db.createObjectStore('feira_meta', { keyPath: 'chave' });
            if (evento.oldVersion === 1) {
                // Os registros anteriores existem na fila, mas o saldo ainda é bruto.
                const pendentes = migracao.objectStore('vendas_pendentes').getAll();
                pendentes.onsuccess = () => {
                    const saidas = new Map();
                    for (const venda of pendentes.result) {
                        for (const [id, qtd] of quantidadesVendidas(venda)) saidas.set(id, (saidas.get(id) || 0) + qtd);
                    }
                    const catalogo = migracao.objectStore('produtos');
                    for (const [id, quantidade] of saidas) {
                        const pedido = catalogo.get(id);
                        pedido.onsuccess = () => {
                            const produto = pedido.result;
                            if (produto) catalogo.put({ ...produto, estoque_disponivel: Math.max(0, saldoLocal(produto) - quantidade) });
                        };
                    }
                };
            }
        };
        req.onsuccess = () => {
            req.result.onversionchange = () => req.result.close();
            resolve(req.result);
        };
        req.onerror = () => reject(req.error);
        req.onblocked = () => reject(new Error('Feche as outras abas do PDV e tente novamente.'));
    });
}

function resultadoIDB(req) {
    return new Promise((resolve, reject) => {
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
    });
}

async function noBancoOffline(tabelas, modo, acao) {
    const db = await abrirBancoOffline();
    const tx = db.transaction(tabelas, modo);
    const fim = new Promise((resolve, reject) => {
        tx.oncomplete = resolve;
        tx.onabort = () => reject(tx.error || new Error('Operação local interrompida.'));
    });
    // Registra o tratamento antes de qualquer operação pendente da transação.
    fim.catch(() => {});
    try {
        const valor = await acao(tx);
        await fim;
        return valor;
    } catch (erro) {
        try { tx.abort(); } catch (_) { /* a transação já terminou */ }
        throw erro;
    } finally {
        db.close();
    }
}

function quantidadesVendidas(venda) {
    const quantidades = new Map();
    for (const item of venda.itens || []) {
        const id = Number(item.produto_id);
        const quantidade = Number(item.quantidade);
        if (Number.isInteger(id) && Number.isInteger(quantidade) && quantidade > 0) {
            quantidades.set(id, (quantidades.get(id) || 0) + quantidade);
        }
    }
    return quantidades;
}

function saldoLocal(produto) {
    return Number(produto.estoque_disponivel ?? produto.estoque_atual) || 0;
}

function pertenceAoOperador(item) {
    // Filas das versões anteriores não possuíam o campo de operador.
    return item.operador_offline == null || Number(item.operador_offline) === operadorOffline;
}

function vendaExigeConexao(venda) {
    return Boolean(venda.cupom_id || Number(venda.pontos_resgatar) || Number(venda.credito_usar)
        || venda.pagamentos.some(pagamento => pagamento.forma_pagamento === 'vale'));
}

async function consultarEstadoFeira() {
    return noBancoOffline(['feira_meta', 'vendas_pendentes', 'vendas_resultados'], 'readonly', async tx => {
        const [preparo, pendentes, resultados] = await Promise.all([
            resultadoIDB(tx.objectStore('feira_meta').get('preparo')),
            resultadoIDB(tx.objectStore('vendas_pendentes').getAll()),
            resultadoIDB(tx.objectStore('vendas_resultados').getAll()),
        ]);
        return {
            preparo: preparo?.operador === operadorOffline ? preparo : null,
            pendentes: pendentes.filter(pertenceAoOperador),
            outroOperador: pendentes.some(item => !pertenceAoOperador(item)),
            resultados: resultados.filter(item => item.exibir && pertenceAoOperador(item)),
        };
    });
}

let atualizacaoCatalogo;

function sincronizarCatalogoLocal() {
    if (!atualizacaoCatalogo) {
        atualizacaoCatalogo = baixarCatalogo().finally(() => { atualizacaoCatalogo = null; });
    }
    return atualizacaoCatalogo;
}

async function baixarCatalogo() {
    const tabelas = ['produtos', 'vendas_pendentes', 'feira_meta'];
    const revisao = await noBancoOffline(['feira_meta'], 'readonly', tx => resultadoIDB(tx.objectStore('feira_meta').get('revisao')));
    const resp = await fetch('/pdv/api/produtos-offline/', { cache: 'no-store' });
    if (!resp.ok || resp.redirected) throw new Error('Entre no SAS e tente baixar o catálogo novamente.');
    const dados = await resp.json();
    if (Number(dados.operador_id) !== operadorOffline || !Array.isArray(dados.produtos)) {
        throw new Error('O catálogo do operador não pôde ser confirmado.');
    }
    return noBancoOffline(tabelas, 'readwrite', async tx => {
        const meta = tx.objectStore('feira_meta');
        const [pendentes, atual] = await Promise.all([
            resultadoIDB(tx.objectStore('vendas_pendentes').count()),
            resultadoIDB(meta.get('revisao')),
        ]);
        if (pendentes) throw new Error('Sincronize as vendas pendentes antes de atualizar o catálogo.');
        if (atual?.valor !== revisao?.valor) throw new Error('O estoque mudou durante a atualização. Tente novamente.');
        const catalogo = tx.objectStore('produtos');
        catalogo.clear();
        for (const produto of dados.produtos) catalogo.put(produto);
        meta.put({ chave: 'revisao', valor: (atual?.valor || 0) + 1 });
        meta.put({ chave: 'catalogo', operador: operadorOffline, em: dados.gerado_em, produtos: dados.produtos.length });
        return dados;
    });
}

async function buscarProdutosOffline(termo) {
    return noBancoOffline(['produtos', 'feira_meta'], 'readonly', async tx => {
        const meta = await resultadoIDB(tx.objectStore('feira_meta').get('catalogo'));
        if (meta && meta.operador !== operadorOffline) throw new Error('Prepare o catálogo com a conta atual.');
        const produtos = await resultadoIDB(tx.objectStore('produtos').getAll());
        const busca = termo.toLowerCase();
        const exatos = produtos.filter(p => p.sku.toLowerCase() === busca || p.codigo_barras === termo || p.ean === termo);
        return (exatos.length ? exatos : produtos.filter(p =>
            p.nome.toLowerCase().includes(busca) || p.sku.toLowerCase().includes(busca)
        )).slice(0, 10);
    });
}

async function registrarNoAparelho(payload, { offline, verificarEnvio = false, vendaId = null } = {}) {
    const tabelas = ['produtos', 'vendas_pendentes', 'vendas_resultados', 'feira_meta'];
    return noBancoOffline(tabelas, 'readwrite', async tx => {
        const fila = tx.objectStore('vendas_pendentes');
        const resultados = tx.objectStore('vendas_resultados');
        const meta = tx.objectStore('feira_meta');
        const chave = payload.uuid_offline;
        const [pendente, anterior, catalogo, revisao] = await Promise.all([
            resultadoIDB(fila.get(chave)), resultadoIDB(resultados.get(chave)),
            resultadoIDB(meta.get('catalogo')), resultadoIDB(meta.get('revisao')),
        ]);
        if (pendente) {
            if (!pertenceAoOperador(pendente)) throw new Error('Esta venda pertence a outro operador.');
            return { somenteConfirmar: Boolean(pendente.somente_confirmar_envio) };
        }
        if (anterior) return { somenteConfirmar: anterior.status === 'revisao' };
        if (!offline && catalogo?.operador !== operadorOffline) return {};

        const estoque = tx.objectStore('produtos');
        const quantidades = quantidadesVendidas(payload);
        const produtos = await Promise.all([...quantidades].map(([id]) => resultadoIDB(estoque.get(id))));
        const incompleto = produtos.some(produto => !produto);
        const insuficiente = produtos.find(produto => produto && saldoLocal(produto) < quantidades.get(produto.id));
        const erro = !quantidades.size || incompleto || (catalogo && catalogo.operador !== operadorOffline)
            ? 'Produto fora do catálogo deste aparelho. Prepare o PDV antes de vender sem sinal.'
            : insuficiente ? 'Estoque local insuficiente para ' + insuficiente.nome + '.'
            : offline && vendaExigeConexao(payload) ? 'Cupom, vale e saldo do cliente precisam de conexão.' : '';

        if (offline && erro && !verificarEnvio) throw new Error(erro);
        const somenteConfirmar = Boolean(offline && erro);
        if (!somenteConfirmar) {
            for (const produto of produtos) {
                if (!produto) continue;
                const qtd = quantidades.get(produto.id);
                estoque.put({ ...produto, estoque_disponivel: Math.max(0, saldoLocal(produto) - qtd), estoque_atual: Math.max(0, Number(produto.estoque_atual) - qtd) });
            }
            meta.put({ chave: 'revisao', valor: (revisao?.valor || 0) + 1 });
        }
        if (offline) {
            fila.put({
                ...payload, operador_offline: operadorOffline, salva_em: new Date().toISOString(),
                somente_confirmar_envio: somenteConfirmar,
            });
        } else {
            resultados.put({ uuid_offline: chave, operador_offline: operadorOffline, status: 'sincronizada', vendaId, exibir: false });
        }
        return { somenteConfirmar };
    });
}

function enfileirarVendaOffline(payload, verificarEnvio = false) {
    return registrarNoAparelho(payload, { offline: true, verificarEnvio });
}

async function sincronizarVendasPendentes(csrftoken) {
    const estado = await consultarEstadoFeira();
    if (!estado.pendentes.length) return { alteradas: 0, pendentes: 0 };
    const vendas = estado.pendentes.slice(0, 50);
    const resp = await fetch('/pdv/api/sincronizar-offline/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
        body: JSON.stringify({ vendas }),
    });
    if (resp.redirected || resp.status === 401 || resp.status === 403) {
        throw new Error('Entre novamente no SAS com a conta que registrou as vendas.');
    }
    if (!resp.ok) throw new Error('Servidor indisponível. As vendas continuam no aparelho.');
    const dados = await resp.json();
    let alteradas = 0;
    await noBancoOffline(['vendas_pendentes', 'vendas_resultados'], 'readwrite', async tx => {
        const fila = tx.objectStore('vendas_pendentes');
        const resultados = tx.objectStore('vendas_resultados');
        for (const resultado of dados.resultados) {
            const venda = await resultadoIDB(fila.get(resultado.uuid_offline));
            if (!venda || (!resultado.ok && !resultado.pendente_revisao)) continue;
            const status = resultado.pendente_revisao ? 'revisao'
                : resultado.status_venda === 'pendente_aprovacao' ? 'aprovacao' : 'sincronizada';
            resultados.put({
                uuid_offline: venda.uuid_offline, operador_offline: operadorOffline, exibir: true,
                status, vendaId: resultado.venda_id, erro: resultado.erro, em: venda.salva_em,
                total: venda.pagamentos.reduce((soma, pagamento) => soma + Number(pagamento.valor), 0),
            });
            fila.delete(resultado.uuid_offline);
            alteradas++;
        }
    });
    return { alteradas, pendentes: estado.pendentes.length - alteradas };
}

let sincronizacaoEmAndamento = false;
let preparandoFeira = false;
let avisoFeira = '';

async function sincronizarFilaPDV(manual = false) {
    const token = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
    if (!token || !navigator.onLine || sincronizacaoEmAndamento) return;
    sincronizacaoEmAndamento = true;
    try {
        let alteradas = 0;
        let lote;
        do {
            lote = await sincronizarVendasPendentes(token);
            alteradas += lote.alteradas;
        } while (lote.alteradas && lote.pendentes);
        if (alteradas && !lote.pendentes) await sincronizarCatalogoLocal().catch(() => {});
        const estado = await consultarEstadoFeira();
        avisoFeira = estado.outroOperador ? 'Há vendas de outro operador neste aparelho. Use a conta que fez essas vendas.'
            : estado.pendentes.length ? 'Ainda há vendas aguardando envio.'
            : alteradas || manual ? 'Envio finalizado. Confira a situação das vendas abaixo.' : avisoFeira;
    } catch (erro) {
        avisoFeira = erro instanceof TypeError ? 'A conexão oscilou. As vendas continuam no aparelho.' : erro.message;
    } finally {
        sincronizacaoEmAndamento = false;
        await atualizarIndicadorOffline();
    }
}

async function prepararAparelhoFeira() {
    if (preparandoFeira || !navigator.onLine) return;
    preparandoFeira = true;
    avisoFeira = 'Baixando catálogo e a tela do PDV…';
    await atualizarIndicadorOffline();
    try {
        const estado = await consultarEstadoFeira();
        if (estado.pendentes.length) await sincronizarFilaPDV();
        const dados = await sincronizarCatalogoLocal();
        const resposta = await fetch(PAGINA_FEIRA, { cache: 'no-store' });
        if (!resposta.ok || resposta.redirected) throw new Error('Entre no SAS para preparar este aparelho.');
        const pagina = new DOMParser().parseFromString(await resposta.clone().text(), 'text/html');
        if (pagina.getElementById('modoFeira')?.dataset.paginaFeira !== '1') {
            throw new Error('A página offline não pôde ser verificada.');
        }
        if (!navigator.serviceWorker.controller) {
            await new Promise((resolve, reject) => {
                const fim = setTimeout(() => reject(new Error('Reabra o PDV com internet e tente preparar novamente.')), 6000);
                navigator.serviceWorker.addEventListener('controllerchange', () => { clearTimeout(fim); resolve(); }, { once: true });
            });
        }
        const arquivos = [...pagina.querySelectorAll('script[src], link[rel=stylesheet][href], img[src]')]
            .map(el => new URL(el.getAttribute('src') || el.getAttribute('href'), location.origin))
            .filter(url => url.origin === location.origin && url.pathname.startsWith('/static/'))
            .map(url => url.href);
        const cache = await caches.open(CACHE_FEIRA);
        await cache.addAll([...new Set(arquivos)]);
        await cache.put(PAGINA_FEIRA, resposta);
        if (navigator.storage?.persist) await navigator.storage.persist().catch(() => false);
        await noBancoOffline(['feira_meta'], 'readwrite', tx => resultadoIDB(
            tx.objectStore('feira_meta').put({ chave: 'preparo', operador: operadorOffline, em: dados.gerado_em })
        ));
        avisoFeira = 'Pronto para vender sem sinal neste navegador.';
    } catch (erro) {
        avisoFeira = 'Não foi possível preparar o aparelho. ' + erro.message;
    } finally {
        preparandoFeira = false;
        await atualizarIndicadorOffline();
    }
}

async function atualizarIndicadorOffline() {
    const painel = document.getElementById('modoFeira');
    if (!painel) return;
    const offline = !navigator.onLine;
    const voltarCompleto = document.getElementById('pdvCompletoFeira');
    if (voltarCompleto) voltarCompleto.hidden = offline;
    const botaoPreparar = document.getElementById('prepararFeira');
    const botaoSincronizar = document.getElementById('sincronizarFeira');
    botaoPreparar.disabled = offline || preparandoFeira || sincronizacaoEmAndamento;
    botaoSincronizar.disabled = offline || preparandoFeira || sincronizacaoEmAndamento;
    try {
        const estado = await consultarEstadoFeira();
        const { preparo, pendentes, resultados, outroOperador } = estado;
        const revisoes = resultados.filter(venda => venda.status === 'revisao' || venda.status === 'aprovacao').length;
        const revisar = document.getElementById('revisarFeira');
        if (revisar) revisar.hidden = offline || !resultados.some(venda => venda.status === 'revisao');
        const sincronizadas = resultados.length - revisoes;
        const disponivel = preparo && await (await caches.open(CACHE_FEIRA)).match(PAGINA_FEIRA);
        document.getElementById('situacaoFeira').textContent = disponivel
            ? 'Aparelho preparado em ' + new Date(preparo.em).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
            : 'Prepare o aparelho com internet antes de sair.';
        document.getElementById('indicadorOffline').textContent = offline ? 'Sem conexão · vendas registradas neste aparelho' : '';
        document.getElementById('feiraContagem').textContent =
            pendentes.length + ' aguardando envio · ' + sincronizadas
            + (sincronizadas === 1 ? ' sincronizada' : ' sincronizadas') + ' · ' + revisoes + ' para revisão ou aprovação';
        document.getElementById('feiraAviso').textContent = avisoFeira || (
            outroOperador ? 'Há vendas de outro operador. Entre com a conta que as registrou.' : ''
        );
        const lista = document.getElementById('feiraVendas');
        lista.replaceChildren(...[...pendentes, ...resultados].sort((a, b) =>
            (b.em || b.salva_em || '').localeCompare(a.em || a.salva_em || '')
        ).slice(0, 12).map(venda => {
            const item = document.createElement('li');
            const identificacao = venda.vendaId ? 'Venda #' + venda.vendaId : venda.uuid_offline.slice(0, 8);
            const total = venda.total ?? venda.pagamentos.reduce((soma, pagamento) => soma + Number(pagamento.valor), 0);
            const estadoVenda = venda.status === 'revisao' ? 'Em revisão · ' + venda.erro
                : venda.status === 'aprovacao' ? 'Aguardando aprovação'
                : venda.status === 'sincronizada' ? 'Sincronizada'
                : venda.somente_confirmar_envio ? 'Envio a conferir' : 'Aguardando rede';
            item.textContent = identificacao + ' · ' + dinheiroFeira.format(total) + ' · ' + estadoVenda;
            return item;
        }));
        if (offline || pendentes.length || outroOperador) painel.open = true;
    } catch (erro) {
        document.getElementById('situacaoFeira').textContent = 'O navegador não disponibilizou o armazenamento local.';
    }
}

window.addEventListener('offline', atualizarIndicadorOffline);
window.addEventListener('online', () => sincronizarFilaPDV());
document.addEventListener('DOMContentLoaded', async () => {
    document.getElementById('prepararFeira')?.addEventListener('click', prepararAparelhoFeira);
    document.getElementById('sincronizarFeira')?.addEventListener('click', () => sincronizarFilaPDV(true));
    await atualizarIndicadorOffline();
    if (navigator.onLine) {
        await sincronizarFilaPDV();
        const catalogo = await noBancoOffline(['feira_meta'], 'readonly', tx =>
            resultadoIDB(tx.objectStore('feira_meta').get('catalogo'))
        ).catch(() => null);
        if (!catalogo || catalogo.operador !== operadorOffline || Date.now() - Date.parse(catalogo.em) > 5 * 60 * 1000) {
            await sincronizarCatalogoLocal().catch(() => {});
        }
    }
    setInterval(async () => {
        if (navigator.onLine) {
            const estado = await consultarEstadoFeira().catch(() => null);
            if (estado?.pendentes.length) sincronizarFilaPDV();
        }
    }, 30000);
});
