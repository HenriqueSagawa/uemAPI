# Changelog

Todas as mudanças relevantes deste projeto são registradas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o
projeto usa [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Unreleased]

### Adicionado

- Rota `/v1/ru/hoje`, que devolve só o cardápio do dia corrente (fuso de
  Brasília), com `404 not_found` quando não há cardápio publicado para a data.
- `centro_sigla` preenchido nos 67 cursos, com a evidência oficial de cada vínculo
  em `reviews/2026-12-22-vinculos-centros/`. O filtro `/v1/cursos?centro=...` passa
  a devolver resultados.
- Chave `vinculos_centros` no manifesto do snapshot. A geração recusa vínculo sem
  evidência, com ID divergente ou com centro inexistente.
- CORS liberado para qualquer origem, só com `GET` e sem credenciais: páginas web
  podem chamar a API direto do navegador, e as respostas de erro também são
  legíveis.
- Parâmetro `q` em `/v1/cursos` e `/v1/departamentos`, que busca por parte do nome
  sem diferenciar acentos nem maiúsculas. `?q=comput` encontra Ciência da
  Computação.

### Alterado

- Os filtros de `/v1/cursos` e `/v1/departamentos` passam a ignorar acentos:
  `grau=medico` e `grau=Médico` devolvem o mesmo resultado.

### Documentação

- Instância pública <https://uem-api.vercel.app> e deploy automático na Vercel a
  cada push na `main` documentados no README e em `docs/ru.md`.

## [0.2.0] - 2026-12-11

### Adicionado

- Restaurante Universitário em `/v1/ru` (cardápio e informações operacionais) e
  `/v1/ru/cardapio` (somente o cardápio), com schemas estritos, proveniência e
  resposta `503 data_unavailable` quando o cardápio não está carregado.
- Campo aditivo `ru` em `/v1/health`, com o estado do cardápio e do operacional.
- Coletor `app.collectors.ru` para a página principal `https://ru.uem.br/`, com
  inferência do ano das datas, preços em centavos, horários em `HH:MM` e descarte
  de contatos pessoais.
- Campo `dias_descartados` no cardápio para linhas com data repetida na fonte,
  que não podem ser atribuídas a um dia.
- Pipeline do RU: `scripts/update_ru.py` (prévia, `--check`, `--write` e lotes de
  revisão) e `scripts/validate_ru.py` (vínculo entre dado, prévia, decisão,
  aprovação e fonte).
- Workflow `ru-weekly` e `scripts/ru_weekly.py`: atualização semanal automática
  do cardápio, com ensaio via `workflow_dispatch`, agendamento ligado pela
  variável `RU_WEEKLY_ENABLED`, issue para mudanças no operacional e hook de
  deploy opcional (`RU_DEPLOY_HOOK_URL`).
- Teste de fumaça do contêiner passa a exigir o RU carregado em `/v1/health`.
- Licença MIT, guia de contribuição, código de conduta, política de segurança,
  suporte, modelos de issue e de pull request, CODEOWNERS e este changelog.

### Dados

- Primeira captura real do RU publicada em `data/ru/`: cardápio de 07/12 a
  11/12/2026, com as duas linhas rotuladas 09/12 descartadas por data repetida
  na fonte, e informações operacionais revisadas manualmente.
- Fonte `ru_uem` aprovada, com reutilização verificada para os campos publicados
  e revisão a cada 7 dias.
- Aprovação permanente da atualização automática do cardápio em
  `reviews/ru-publicacao/`, válida até 07/12/2027. Horários, preços, pagamento,
  identificação, fornecedores, endereço e contatos continuam exigindo revisão
  manual.
- O snapshot acadêmico (câmpus, centros, departamentos e cursos) não mudou.

### Limitações conhecidas

- O ano das datas do cardápio é inferido; a fonte não informa a data de
  publicação.
- Mudanças diárias divulgadas no Instagram não são capturadas.
- Uma atualização de `data/ru/` só chega ao endpoint após reinício ou redeploy.

## [0.1.0] - 2026-11-20

### Adicionado

- API FastAPI com rotas de lista e detalhe para câmpus, centros, departamentos e
  cursos de graduação em `/v1`.
- Paginação, filtros, schemas Pydantic, respostas de erro padronizadas,
  proveniência por registro e documentação OpenAPI.
- Carregamento e validação do snapshot completo na inicialização, com resposta
  503 quando os dados estão ausentes ou inválidos.
- Pipeline determinístico de geração do snapshot a partir dos lotes revisados.
- Mapeamento persistente de IDs de cursos em `reviews/course-ids.json`.
- Modo `--check` para detectar divergência entre `data/` e a geração revisada.
- Validação de publicação que confere snapshot, fontes aprovadas e registro de
  aprovação.
- Imagem Docker com o snapshot revisado e teste de fumaça no CI.
- Documentação de identificadores de câmpus, identidade de cursos, revisão de
  prévias, geração do snapshot e inventário de fontes.

### Dados

- Primeiro snapshot publicado: 7 câmpus, 7 centros, 49 departamentos e 67 cursos
  presenciais de graduação.
- Captura mais recente: `2026-10-22T17:58:32.788772+00:00`.
- Fontes aprovadas para o escopo publicado: `campi_uem`, `centros_pld` e
  `cursos_graduacao`.
- Aprovação registrada em `reviews/2026-11-20-publicacao/`.

### Limitações conhecidas

- Cursos EaD não incluídos.
- `status` mantido como `desconhecido`.
- Vínculos de centro e departamento não preenchidos.
- Três cursos com `grau` nulo e valores de grau não normalizados.
- Completude e atualidade das listas de departamentos não verificadas.

[Unreleased]: https://github.com/HenriqueSagawa/uemAPI/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/HenriqueSagawa/uemAPI/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/HenriqueSagawa/uemAPI/releases/tag/v0.1.0
