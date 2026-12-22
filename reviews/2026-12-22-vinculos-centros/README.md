# Vínculo dos cursos com os centros

Conferência de 22 de dezembro de 2026. O objetivo foi preencher `centro_sigla`
nos 67 cursos presenciais usando somente documentos e páginas oficiais da UEM.
Os 67 vínculos foram comprovados, sem divergência entre as fontes consultadas.

| Centro | Cursos |
| --- | ---: |
| CTC | 24 |
| CCH | 16 |
| CCS | 8 |
| CCE | 6 |
| CCA | 5 |
| CSA | 5 |
| CCB | 3 |

[`vinculos.json`](vinculos.json) registra, para cada curso, o centro e as
evidências: fonte, URL, localização no documento e trecho observado.
[`capturas.json`](capturas.json) guarda URL, horário, tamanho e SHA-256 de cada
arquivo consultado. Os arquivos brutos não são versionados.

## Fontes usadas

1. **Projetos pedagógicos vinculados nas páginas da PEN** (`ppc_graduacao`). O
   formulário padrão tem o item 1.2, "Órgãos de Vinculação e Local de Oferta do
   Curso", com o campo `Centro`. Quando o arquivo é a resolução que aprova o
   projeto, a evidência é o Conselho Interdepartamental do centro que a emitiu.
2. **Páginas de graduação dos centros**: CTC, CCH, CCE e CCB, e a lista de projetos
   pedagógicos do CCS. As páginas do CCH e do CCE apontam para as mesmas URLs da
   PEN usadas no snapshot; a correspondência foi feita pelo código da URL, não pelo nome.
3. **Resolução 205/2024-CI/CCH** e **notícia institucional da UEM**, para os dois
   casos descritos abaixo.

Dos 67 cursos, 50 têm duas ou mais evidências registradas e 17 têm uma.

## Casos que exigiram conferência própria

- **Serviço Social, sede.** O projeto vinculado na PEN cita apenas Ivaiporã. A
  Resolução 205/2024-CI/CCH, art. 1º, aprova o projeto com oferta no CRV e no
  Câmpus Sede.
- **Engenharia Têxtil, sede.** O projeto vinculado na PEN cita Goioerê. A página do
  CTC lista o curso também no Câmpus Sede.
- **Engenharia de Controle e Automação, sede.** O arquivo da PEN não informa o
  centro. A notícia oficial da UEM diz que o curso é vinculado ao CTC.
- **Engenharia de Produção, sede.** O arquivo da PEN não informa o centro. A página
  do CTC lista o curso em quatro ênfases.
- **Arquitetura e Urbanismo, Engenharia de Computação e Tecnologia em Gastronomia,
  Umuarama.** Não há projeto vinculado na PEN. A página do CTC lista os três.
- **Biomedicina e Secretariado Executivo Trilíngue.** Os documentos são
  digitalizados, sem texto extraível; a primeira página foi lida na imagem.

## Fontes consultadas e não usadas como evidência

- **SIGAA público**: a consulta de cursos de graduação não devolveu nenhum curso.
- **Base de Dados 2026 (ano base 2025)**: informa só a quantidade de cursos por
  centro, sem dizer quais são.
- **Site do CCA**: não respondeu. Os cinco cursos do CCA têm como evidência os
  projetos pedagógicos publicados pela PEN.

## Departamentos

Os 49 departamentos publicados já tinham `centro_sigla`. As sete páginas da PLD
foram relidas em 22/12/2026 e continuam sem três departamentos que aparecem no
SIGAA, na Base de Dados 2026 e no organograma da UEM: Enfermagem (DEN, CCS),
Psicologia (DPI, CCH) e Engenharia Química (DEQ, CTC). Eles não foram incluídos
neste lote.

## Limites

- `departamento_sigla` dos cursos continua `null` e não foi revisado aqui.
- As evidências mostram o centro do curso, não sua situação atual.
- As fontes de apoio permanecem `candidate` no catálogo. Este lote não substitui o
  registro de aprovação de publicação, que é uma decisão da manutenção.
