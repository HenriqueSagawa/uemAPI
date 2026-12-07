# Restaurante Universitário

O endpoint do RU cobre duas partes com ciclos de atualização diferentes:

- **cardápio semanal**, atualizado automaticamente toda segunda-feira;
- **informações operacionais**, alteradas apenas após revisão manual.

A fonte é a página principal `https://ru.uem.br/`. O conteúdo é renderizado em
tiles `collective.cover` do Plone, sem uma API JSON pública separada. A página
`/cardapio-1` existe, mas já esteve desatualizada e não é usada pelo coletor.

## Rotas

| Rota | Conteúdo |
| --- | --- |
| `GET /v1/ru` | cardápio + operacional |
| `GET /v1/ru/cardapio` | somente o cardápio |
| `GET /v1/health` | estado acadêmico e campo aditivo `ru` |

O `/v1/ru` exige as duas partes. O `/v1/ru/cardapio` continua disponível quando
apenas o operacional está ausente. Quando o cardápio falta, as duas rotas
respondem `503 data_unavailable`.

## Estrutura da fonte

O coletor depende das classes CSS da página, nunca dos UUIDs dos tiles:

- `.ru-cardapio`, `.ru-dia`, `.ru-data strong`;
- `.ru-opcao.tradicional`, `.ru-opcao.vegetariano`, `.ru-prato li`;
- `.valores-ru-lista`, `.valor-item`;
- `.pagamento-bloco`, `.forma-item`;
- `.identificacao-lista`, `.identificacao-aviso`;
- `.card-unico-ru`, `.info-centro`, `.horario-item`;
- `.fornecedores-pulldown`, `.fornecedores-card`;
- `.contatos-pulldown`, `.contato-ru-emails`.

Contatos nominais, e-mails pessoais e ramais individuais são descartados. Só
entram os canais institucionais e o telefone geral.

## Inferência do ano

A página mostra apenas `dd/mm`. O coletor gera candidatos para o ano anterior,
o atual e o seguinte, aplica virada de ano quando necessário e exige:

- datas em ordem crescente;
- dias úteis;
- mesma semana ISO;
- menor distância até a data da captura.

Empate ou ausência de semana válida interrompe a geração e exige revisão.
O campo `ano_inferido` fica sempre `true`.

## Datas repetidas na fonte

Quando a página publica o mesmo `dd/mm` em mais de uma linha, não há como
comprovar qual linha corresponde à data real. O coletor não corrige nem
redistribui as datas: todas as linhas com o rótulo repetido saem de `dias` e
vão para `dias_descartados`, com `rotulo_origem`, `motivo` e os pratos como
aparecem na fonte. O período e a inferência do ano usam apenas os dias com data
única; se nenhum restar, a geração falha.

A primeira captura publicada (7/12/2026) teve esse caso: a página mostrava
`09/12` duas vezes, e as duas linhas foram descartadas.

## Coleta

```bash
python -m app.collectors.ru \
  --html caminho/para/ru.html \
  --consultado-em 2026-11-30T10:35:00-03:00 \
  > /tmp/ru-previa.json
```

O comando não acessa a rede e não grava em `data/`.

## Geração e verificação

Prévia sem escrita:

```bash
python scripts/update_ru.py \
  --html caminho/para/ru.html \
  --consultado-em 2026-11-30T10:35:00-03:00
```

Gravar apenas o cardápio:

```bash
python scripts/update_ru.py \
  --html caminho/para/ru.html \
  --consultado-em 2026-11-30T10:35:00-03:00 \
  --target cardapio --write
```

Gravar o operacional exige revisão explícita:

```bash
python scripts/update_ru.py \
  --html caminho/para/ru.html \
  --consultado-em 2026-11-30T10:35:00-03:00 \
  --target all --write --allow-operacional
```

Verificar se `data/ru/` corresponde exatamente à captura:

```bash
python scripts/update_ru.py \
  --html caminho/para/ru.html \
  --consultado-em 2026-11-30T10:35:00-03:00 \
  --check
```

O comando falha quando o arquivo está ausente ou divergente. A escrita é
atômica e o conteúdo é revalidado antes da substituição.

Para registrar um lote de revisão:

```bash
python scripts/update_ru.py \
  --html caminho/para/ru.html \
  --consultado-em 2026-11-30T10:35:00-03:00 \
  --target cardapio \
  --batch-dir reviews/ru/2026-11-30
```

O lote contém `capturas.json` e `previa.json`. Para cada parte incluída em
`--target`, ele também grava a decisão correspondente: o cardápio recebe uma
decisão automática `aprovado` e o operacional, uma decisão `pendente` até a
revisão manual. O diretório não pode ser sobrescrito.

## Revisão e aprovação

O manifesto [`reviews/ru-inputs.json`](../reviews/ru-inputs.json), criado a partir
do modelo [`ru-inputs.modelo.json`](../reviews/ru-inputs.modelo.json), liga cada
parte publicada à sua prévia e à sua decisão. Cada lote de revisão gerado com
`--batch-dir` fornece os arquivos apontados por ele.

Cada decisão registra:

- `tipo`: `cardapio` ou `operacional`;
- `decisao`: `aprovado`, `rejeitado` ou `pendente`;
- `automatico`: `true` somente para o cardápio;
- `justificativa` e `evidencias`;
- `data_decisao` com fuso;
- `impressao`: SHA-256 canônico da parte correspondente.

A aprovação permanente fica em
[`reviews/ru-publicacao/aprovacao.json`](../reviews/ru-publicacao/aprovacao.json)
e segue o modelo
[`aprovacao.modelo.json`](../reviews/ru-publicacao/aprovacao.modelo.json).
Ela autoriza atualização automática **apenas** do cardápio. Horários, preços,
pagamento, identificação, fornecedores, endereço e contatos continuam exigindo
decisão manual.

## Validação

```bash
python scripts/validate_ru.py
python scripts/validate_ru.py --require
```

Sem arquivos, o comando informa que o snapshot do RU não existe e termina com
sucesso; com `--require`, falha. Com dados publicados, ele confere:

- schemas e unicidade dos registros;
- vínculo entre dado, prévia e decisão pela impressão digital;
- decisão aprovada e compatível com a política automática/manual;
- aprovação vigente e com todos os campos operacionais sob revisão;
- fonte `ru_uem` aprovada, verificada, dentro do intervalo de revisão e
  declarando o dataset `ru`.

## Limitações

- O ano das datas do cardápio é inferido.
- Linhas com data repetida na fonte ficam fora de `dias` e aparecem em
  `dias_descartados`.
- A fonte não informa a data de publicação.
- Mudanças diárias anunciadas no Instagram não são capturadas.
- O cardápio pode mudar sem aviso prévio.
- A página não lista empresas fornecedoras; publica regras de entrega,
  documentação fiscal e pagamento.
- Contatos pessoais não fazem parte do escopo.
- A atualização do arquivo só chega ao endpoint após reinício ou redeploy.
