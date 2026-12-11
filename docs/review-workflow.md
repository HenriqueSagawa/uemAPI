# Revisão local de prévias de câmpus, centros, departamentos e cursos

As prévias produzidas pelos coletores são candidatas. O comando de revisão compara duas prévias do mesmo dataset, destaca mudanças e associa decisões registradas a versões específicas de cada registro. Ele não acessa a rede, não altera as prévias e não cria arquivos em `data/`.

Uma [execução com capturas reais de câmpus e centros](../reviews/2026-10-16-campi-centros/README.md) registra URLs, horários, hashes, justificativas por registro e instruções de reprodução local. As decisões técnicas desse lote estão disponíveis para revisão. A aprovação do snapshot e das condições de reutilização é uma etapa separada e, para a v0.1.0, está registrada em [`reviews/2026-11-20-publicacao/`](../reviews/2026-11-20-publicacao/README.md).

## Preparar as prévias

Salve a saída de uma captura atual. Informe a data e a hora em que o HTML foi obtido, com fuso horário:

```bash
python -m app.collectors.campi \
  --html caminho/para/campi-atual.html \
  --consultado-em 2026-09-26T12:00:00-03:00 \
  > /tmp/campi-atual.json
```

Para centros, use `python -m app.collectors.centros` com os mesmos argumentos. Guarde a prévia anterior se quiser acompanhar o que mudou. Se não houver uma, a revisão tratará todos os registros atuais como candidatos novos.

Ao carregar uma prévia de centros, a revisão exige que cada `id` corresponda à `sigla` em minúsculas, conforme a regra do coletor. Uma divergência interrompe a análise antes de registrar aprovações.

## Comparar e criar um modelo de decisões

```bash
python -m app.review.previews \
  --dataset campi \
  --atual /tmp/campi-atual.json \
  --anterior caminho/para/campi-anterior.json \
  --modelo-decisoes /tmp/decisoes-campi.json \
  > /tmp/revisao-campi.json
```

Retire `--anterior` na primeira revisão. Para centros, troque `--dataset campi` por `--dataset centros` e use as prévias correspondentes. `--modelo-decisoes` cria um arquivo novo e recusa sobrescrever um existente. O relatório contém `comparacao.mudancas`, com inclusões, remoções e diferenças por campo, e `revisao.registros`, com a situação de cada decisão. Mudanças na proveniência da prévia aparecem em `comparacao.proveniencia_alterada`.

## Registrar e conferir decisões

Edite o modelo gerado. Para cada registro atual e cada remoção, preencha:

- `decisao`: `aprovado`, `rejeitado` ou `pendente`;
- `justificativa`: motivo da decisão;
- `evidencias`: lista de URLs ou caminhos de documentos conferidos;
- `data_decisao`: data e hora em ISO 8601 com fuso, para decisões finais.

Decisões finais exigem justificativa, pelo menos uma evidência e data. O Git registra quem alterou o manifesto; evite incluir nomes ou contatos pessoais nele. Depois, confira o relatório novamente:

```bash
python -m app.review.previews \
  --dataset campi \
  --atual /tmp/campi-atual.json \
  --anterior caminho/para/campi-anterior.json \
  --decisoes /tmp/decisoes-campi.json \
  > /tmp/revisao-campi-final.json
```

Cada decisão usa a `impressao` gerada para o registro e sua proveniência. Uma mudança de nome, ID, sigla, cidade, fonte, link de centro, status ou proveniência torna a decisão anterior `decisao_desatualizada`. Uma nova data de captura, sozinha, não a invalida. Registros removidos têm decisões próprias. Decisões que não correspondem a um registro atual ou a uma remoção aparecem em `decisoes_obsoletas`; IDs ausentes ou inesperados aparecem em `inconsistencias_cobertura`.

`todos_itens_aprovados` indica apenas que as decisões do relatório foram registradas e que não há inconsistências de cobertura. O relatório permanece `publicavel: false`: a origem dos arquivos locais não é autenticada e a revisão de uma prévia não substitui a aprovação do snapshot completo. A publicação da v0.1.0 foi registrada separadamente em [`reviews/2026-11-20-publicacao/`](../reviews/2026-11-20-publicacao/README.md).

## Departamentos de um centro

A revisão de departamentos recebe a prévia de uma única página de centro produzida por
`app.collectors.departamentos`. Gere a captura atual e, se disponível, uma captura anterior
do **mesmo centro**. Por exemplo:

```bash
python -m app.collectors.departamentos \
  --html caminho/para/departamentos-ctc-atual.html \
  --centro CTC \
  --consultado-em 2026-09-26T12:00:00-03:00 \
  > /tmp/departamentos-ctc-atual.json

python -m app.review.previews \
  --dataset departamentos \
  --atual /tmp/departamentos-ctc-atual.json \
  --anterior caminho/para/departamentos-ctc-anterior.json \
  --modelo-decisoes /tmp/decisoes-departamentos-ctc.json
```

Omita `--anterior` na primeira revisão. O comando recusa prévias de centros diferentes,
IDs incompatíveis com as siglas e a saída do coletor consolidado. Mudanças nos registros,
na auditoria ou nas exclusões exigem nova conferência. O relatório mantém a completude
dos departamentos do centro como não verificada, mesmo se todas as decisões dos registros
listados forem aprovadas. Ele não aprova o conjunto dos sete centros, não resolve siglas
repetidas entre eles e não grava em `data/`.

A [primeira execução real para os sete centros](../reviews/2026-10-16-departamentos/README.md)
registra capturas identificadas por hash, a prévia consolidada, decisões por centro
e a conferência individual das exclusões. O lote mantém a decisão do DEM pendente
por sua grafia na fonte. Mesmo nos centros sem decisões pendentes de registros,
`todos_itens_aprovados` permanece `false` devido à completude não verificada.

## Cursos presenciais da PEN

Para cursos, revise a **prévia consolidada** gerada por `app.collectors.cursos_consolidados`.
O comando é separado porque o lote também contém entradas sem captura ou com detalhe
inválido. Uma decisão de registro só é oferecida quando o detalhe foi aceito:

```bash
python -m app.review.cursos \
  --atual caminho/para/cursos-consolidados-atual.json \
  --anterior caminho/para/cursos-consolidados-anterior.json \
  --modelo-decisoes /tmp/decisoes-cursos.json \
  > /tmp/revisao-cursos.json
```

Omita `--anterior` na primeira revisão. Edite o modelo com decisões, justificativas,
evidências e datas como descrito acima. Depois execute novamente, substituindo
`--modelo-decisoes` por `--decisoes /tmp/decisoes-cursos.json`.

O campo `id` do modelo é uma **chave de revisão** formada por `campus_id|url_detalhe`;
ele não é o ID da API. Mudanças de nome sob o mesmo link aparecem como alteração do
registro e tornam a decisão anterior desatualizada. Uma URL nova é outra entrada do
índice: aparece como adição, e a URL removida exige uma decisão de remoção própria.
Uma falha ou ausência da captura do detalhe mantém a entrada no índice e aparece em
`inconsistencias_cobertura`, sem gerar uma remoção falsa. A ordem das entradas, o caminho
do arquivo e a hora da captura não alteram a impressão de uma decisão. Mudanças em
capturas fora do índice aparecem em `comparacao.cobertura_alterada`.

O relatório confere as contagens do lote, as seções de câmpus observadas na PEN,
os IDs candidatos, a correspondência entre cada detalhe aceito e sua entrada no índice,
e a proveniência declarada. Capturas fora do índice e a EaD ainda não incluída também
aparecem como pendências. Mesmo com todas as decisões registradas, o resultado fica
`publicavel: false`: o relatório de revisão não é a aprovação de publicação. O snapshot
v0.1.0 usa IDs estáveis de [`reviews/course-ids.json`](../reviews/course-ids.json) e
registra a aprovação em
[`reviews/2026-11-20-publicacao/`](../reviews/2026-11-20-publicacao/README.md);
blocos acadêmicos não desdobrados em ofertas e a EaD permanecem como limitações.

A [primeira execução com capturas reais de cursos](../reviews/2026-10-17-cursos/README.md)
registra o índice, seus 67 detalhes e decisões por entrada, com horários, hashes
e instruções de reprodução. Foram aprovadas tecnicamente 66 correspondências
com as capturas; Engenharia Agrícola ficou pendente pela combinação de habilitação
e grau exibida na fonte. A EaD continua como inconsistência de cobertura, e o
relatório permanece `todos_itens_aprovados: false` e `publicavel: false`.

## Decisões complementares com fontes de apoio

O [lote de 22 de outubro de 2026](../reviews/2026-10-22-pendencias/README.md)
preserva os lotes originais e registra novas decisões para os valores do DEM e
de Engenharia Agrícola. As decisões passaram de pendentes para rejeitadas para
uso canônico, acompanhadas de propostas de normalização com evidências.

As propostas identificam campo, valor observado, valor proposto, impressão da
base e abrangência. Elas não mudam os valores extraídos nem são consumidas pelo
comando de revisão. O pipeline de snapshot confere a impressão e o valor
observado antes de aplicar: a normalização do DEM é aplicada, e a proposta de
Engenharia Agrícola é ignorada por estar fora do modelo canônico. Rejeitar um
candidato incompatível não remove a instituição ou o curso do inventário e não
aprova a publicação.

A revisão de cursos desse lote usa o consolidado de 17/10 com novas decisões:
ela não representa uma recaptura dos 67 detalhes. As demais decisões conservam
as datas e impressões originais.

## Aprovação de publicação

A [aprovação de 20 de novembro de 2026](../reviews/2026-11-20-publicacao/README.md)
registra o escopo da v0.1.0, as fontes aprovadas e as limitações do snapshot. Ela
é conferida por `scripts/validate_publication.py` junto com a geração
determinística e o catálogo de fontes. Uma revisão técnica posterior não altera
`data/` automaticamente: é preciso gerar o snapshot, revisar o diff e registrar
uma nova aprovação.

## Restaurante Universitário

O RU tem um fluxo próprio, porque o cardápio muda toda semana e as informações
operacionais não. Os lotes ficam em `reviews/ru/AAAA-MM-DD/` e são gerados por
`scripts/update_ru.py --batch-dir`. O manifesto
[`reviews/ru-inputs.modelo.json`](../reviews/ru-inputs.modelo.json) liga cada
parte publicada à prévia e à decisão correspondente.

O cardápio pode ser aprovado automaticamente pelo coletor; horários, preços,
pagamento, identificação, fornecedores, endereço e contatos exigem decisão
manual. A política permanente está em
[`reviews/ru-publicacao/`](../reviews/ru-publicacao/README.md) e é conferida por
`scripts/validate_ru.py`. O procedimento completo está em
[`docs/ru.md`](ru.md).
