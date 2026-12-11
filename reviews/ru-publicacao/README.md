# Aprovação de publicação do RU

Em 2 de dezembro de 2026, a manutenção do projeto aprovou a publicação do
cardápio semanal do Restaurante Universitário e a sua atualização automática
após validação do coletor e dos schemas. Em 7 de dezembro de 2026, junto com
a primeira captura publicada, a aprovação foi renovada e a reutilização da fonte
`ru_uem` foi registrada como verificada para os campos publicados.

A decisão estruturada está em [`aprovacao.json`](aprovacao.json). O modelo para
novas aprovações está em [`aprovacao.modelo.json`](aprovacao.modelo.json).

## Escopo aprovado

| Parte | Atualização | Revisão |
| --- | --- | --- |
| Cardápio semanal | automática | impressão digital e schema |
| Horários, preços, pagamento, identificação, fornecedores, endereço e contatos | manual | decisão registrada em lote |

O cardápio só é gravado quando a captura passa pelo coletor, pelos schemas e
pela geração determinística de `data/ru/cardapio.json`. As informações
operacionais exigem `--allow-operacional` e uma decisão manual `aprovado`.

A fonte `ru_uem` foi promovida para `approved` com a primeira captura
publicada, registrada em [`reviews/ru/2026-12-07/`](../ru/2026-12-07/).

Decisões semanais posteriores à aprovação continuam cobertas por ela até
`revisar_em`; não é preciso renovar a aprovação a cada captura.

## Verificação

`scripts/validate_ru.py` confere a aprovação, o vínculo entre dado, prévia e
decisão, e a política automática/manual. A aprovação vence em 7 de dezembro de
2027; depois dessa data o comando falha até que a revisão seja renovada.
