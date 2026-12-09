# Biblioteca de criação

A biblioteca contém referências navegáveis, receitas de edição, famílias tipográficas verificadas na fonte e parâmetros nativos. Use o catálogo local para abrir só os itens relevantes ao objetivo.

```bash
python scripts/consultar.py referencias foil macro --tema captacao --limite 6
python scripts/consultar.py referencias retenção --tema retencao
python scripts/consultar.py referencias combeiro --limite 7
python scripts/consultar.py efeitos transição movimento --limite 8
python scripts/consultar.py fontes legenda --limite 6
python scripts/consultar.py presets Direct
python scripts/consultar.py validar
```

Execute os comandos na pasta da skill. Use `--json` para levar uma seleção ao roteiro, com seus links e critérios. Se estiver sem acesso a Python, abra os TSVs em texto ou planilha e filtre pelas colunas de interesse.

| Arquivo | O que oferece |
| --- | --- |
| [Referências](../catalogos/referencias.tsv) | Peças públicas, canais, galerias, guias técnicos, fontes oficiais e direitos. Cada item tem um ângulo de observação. |
| [Efeitos e animações](../catalogos/efeitos.tsv) | Receitas para cortes, transições, movimento, títulos, legendas, composição, luz e som, com ocasião, execução e cuidado. |
| [Tipografia](../catalogos/fontes.tsv) | Famílias com uso, combinação, licença declarada no repositório do Google Fonts, cobertura latina e link original. |
| [Presets de texto](../presets/texto-estudio.json) | Parâmetros para reproduzir títulos, legendas, identificação e CTA no Estúdio Belletti. |

## Use referências para decidir

1. Defina o problema que a referência precisa resolver. Procure exemplos do nicho para assunto e linguagem e fora do nicho para enquadramento, ritmo ou acabamento.
2. Escolha referências com funções diferentes, por exemplo uma para abertura, uma para enquadramento e uma para tipografia. Anote no roteiro o gesto, a decisão concreta e o ponto em que será aplicado.
3. Verifique se a peça pública está acessível e observe o trecho pertinente antes de atribuir uma técnica ao criador. `http-ok` indica que o URL respondeu ao verificador. `indexado` indica descoberta por busca, com reprodução a conferir. `plataforma-restrita` indica resposta de acesso restrito ao verificador. Esses estados descrevem a checagem de dezembro de 2026.
4. Transforme referência em execução própria. Recrie o princípio com as cartas, cores, voz e ativos da Belletti. Para músicas, fontes, efeitos e imagens de terceiros, confira os termos do ativo no canal e no uso solicitado.

## Leia as rotas de efeitos

- **estudio** usa controles ou a montagem existente do Estúdio Belletti.
- **combeiro** usa uma capacidade do modelo Dica do Combeiro, como placas de texto.
- **preparo** exige tratar ou compor a mídia antes da montagem final. Escolha a ferramenta pelo efeito e pela disponibilidade.
- **captacao** resolve a aparência na gravação. Use somente se houver captação disponível ou se o pedido for orientar uma próxima gravação.

## Aplique as fontes

- **Impacto acessível.** Archivo Black ou League Spartan no gancho, Source Sans 3 ou Atkinson Hyperlegible Next como apoio. Faça o teste de leitura na menor prévia.
- **Dica do Combeiro.** Barlow Condensed em títulos, Barlow em legendas e IBM Plex Mono só quando a leitura de um identificador exigir diferenciação. Evite misturar o terceiro tipo se os dois primeiros já resolverem.
- **Coleções e foil.** Instrument Serif ou Fraunces no título, Instrument Sans ou DM Sans no corpo, usando a superfície de brilho como fundo apenas quando houver contraste.
- **Loja e feira.** Oswald ou Bricolage Grotesque no título, Work Sans ou Inter em hora, local, descrição e CTA.

Escolha primeiro a função, depois a família. Confira caracteres portugueses, acentos em caixa alta, caracteres internacionais relevantes, formas dos números e pesos disponíveis. As fontes são referências de obtenção e combinação. Para uma família externa, prepare a camada com ferramenta que a suporte. No Estúdio nativo, use os estilos disponíveis e o parâmetro de tamanho correspondente. Multiplique X, Y e tamanho por 100 para inserir nos controles que exibem percentuais.

## Gere elementos originais sob demanda

O gerador cria 10 animações com transparência e 8 efeitos sonoros originais por síntese. O vídeo usa FFmpeg e Pillow, com saída ProRes 4444 em MOV. O WAV estéreo é gerado com Python padrão. Registre a combinação aplicada no projeto e use a prévia para conferir o efeito em cima do contexto real.

```bash
python scripts/gerar_efeito.py listar
python scripts/gerar_efeito.py sweep-foil --saida /tmp/brilho-belletti.mov
python scripts/gerar_efeito.py toque-cta --saida /tmp/toque-belletti.wav
```

Coloque a animação sobre a tomada em um editor com composição, redimensione e ajuste a posição, a opacidade e a entrada para o objeto. Exporte o plano tratado e monte no Estúdio Belletti. Importe o WAV diretamente como faixa de áudio. Para efeito de manuseio ou lacre, prefira som real quando a fidelidade do gesto for importante.
