document.addEventListener('DOMContentLoaded', () => {
    const custo = document.getElementById('id_preco_custo');
    const frete = document.getElementById('id_custo_frete');
    const impostos = document.getElementById('id_custo_impostos');
    const margem = document.getElementById('id_margem_desejada');
    const venda = document.getElementById('id_preco_venda');
    if (!custo || !frete || !impostos || !margem || !venda) return;

    const sugestao = document.getElementById('preco-sugerido');
    const bloco = document.getElementById('preco-sugerido-bloco');
    const aplicar = document.getElementById('aplicar-preco-sugerido');
    const moeda = new Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'});
    const maximoEmCentavos = 9_999_999_999;
    const maximoPercentual = 99_999;
    let preencherVenda = venda.value === '' && !venda.validity.badInput;
    let precoSugerido = null;

    function centesimos(campo, maximo) {
        const texto = campo.value.trim();
        if (!/^(?:\d+(?:[,.]\d{0,2})?|[,.]\d{1,2})$/.test(texto)) return null;
        const valor = Math.round(Number(texto.replace(',', '.')) * 100);
        return valor <= maximo ? valor : null;
    }

    function calcular() {
        const custos = [custo, frete, impostos].map(campo => centesimos(campo, maximoEmCentavos));
        const percentual = centesimos(margem, maximoPercentual);
        if (custos.includes(null) || percentual === null || percentual <= 0) return null;

        // Centavos e centésimos de percentual evitam erro de ponto flutuante
        // no arredondamento. Empates seguem o arredondamento Decimal do servidor.
        const numerador = custos.reduce((soma, valor) => soma + valor, 0) * (10_000 + percentual);
        const inteiro = Math.floor(numerador / 10_000);
        const resto = numerador % 10_000;
        const arredondado = inteiro + Number(resto > 5_000 || (resto === 5_000 && inteiro % 2 === 1));
        return arredondado <= maximoEmCentavos ? arredondado : null;
    }

    function atualizarBotao() {
        if (aplicar) aplicar.hidden = precoSugerido === null || centesimos(venda, maximoEmCentavos) === precoSugerido;
    }

    function recalcular() {
        precoSugerido = calcular();
        if (preencherVenda) {
            const valor = precoSugerido === null ? '' : (precoSugerido / 100).toFixed(2);
            venda.value = venda.type === 'number' ? valor : valor.replace('.', ',');
        }
        if (sugestao) sugestao.textContent = precoSugerido === null ? '—' : moeda.format(precoSugerido / 100);
        if (bloco) bloco.hidden = precoSugerido === null;
        atualizarBotao();
    }

    for (const campo of [custo, frete, impostos, margem]) {
        campo.addEventListener('input', recalcular);
    }
    venda.addEventListener('input', () => {
        preencherVenda = venda.value === '' && !venda.validity.badInput;
        atualizarBotao();
    });
    if (aplicar) {
        aplicar.addEventListener('click', () => {
            preencherVenda = true;
            recalcular();
            venda.focus();
        });
    }
    recalcular();
});
