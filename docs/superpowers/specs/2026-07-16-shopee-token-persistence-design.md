# Persistência dos tokens OAuth da Shopee

## Contexto

O fluxo OAuth da Shopee (`/auth/shopee/login` → `/auth/shopee/callback`) já funciona ponta a ponta e foi validado contra o sandbox real: o callback troca o `code` por `access_token`/`refresh_token`, mas hoje só retorna o resultado em JSON, sem persistir nada. O `access_token` expira em ~4h (`expire_in`), então sem persistência a autorização precisaria ser refeita manualmente a cada poucas horas.

O deploy final é na Vercel (serverless, filesystem efêmero), então a persistência precisa ser em um banco externo, não em arquivo local (descarta SQLite em produção).

O objetivo final do projeto é um dashboard multi-tenant, mas o uso atual é interno (uma única loja). O schema deve já comportar múltiplas lojas (chave por `shop_id`) para evitar migração dolorosa depois, sem construir agora a camada de multi-tenant em si (auth de usuários, organizações, etc. ficam fora de escopo).

## Escopo desta etapa

Dentro do escopo:
- Persistir `access_token`, `refresh_token`, `shop_id`, `partner_id` e o horário de expiração no banco, no momento do callback.
- Fazer upsert por `shop_id` (reautorizar a mesma loja atualiza a linha existente, não duplica).
- Criptografar `access_token`/`refresh_token` em repouso.
- Uma função de leitura (`get_shop_tokens(shop_id)`) que devolve os tokens já decriptados, para uso futuro por quem for consumir a API da Shopee.

Fora do escopo (etapas futuras):
- Renovação automática do token via `refresh_token` (endpoint `/api/v2/auth/access_token/get`).
- Qualquer camada de multi-tenant (usuários, organizações, permissões).
- Suite de testes automatizados (o repo não tem nenhuma hoje; verificação nesta etapa é manual).

## Arquitetura

- **Banco**: Postgres gerenciado no [Neon](https://neon.tech) — integração nativa com Vercel, free tier generoso, portável (SQL padrão) caso troque de provider depois.
- **ORM/migrations**: SQLAlchemy (async, driver `asyncpg`) + Alembic. Escolhido em vez de SQL puro porque o projeto vai crescer (mais tabelas conforme o dashboard multi-tenant avança), e o custo de introduzir migrations versionadas agora é baixo comparado a retrofitar depois.
- **Criptografia**: Fernet (biblioteca `cryptography`), chave simétrica em `ENCRYPTION_KEY` (env var, gerada uma vez com `Fernet.generate_key()`).

## Componentes

| Arquivo | Responsabilidade |
|---|---|
| `db.py` | Engine assíncrono do SQLAlchemy + session factory (`async_sessionmaker`), lendo `DATABASE_URL` do ambiente. |
| `models.py` | Tabela `shopee_shops`: `shop_id` (PK, bigint), `partner_id`, `access_token` (texto criptografado), `refresh_token` (texto criptografado), `expires_at` (datetime), `created_at`, `updated_at`. |
| `crypto.py` | `encrypt(value: str) -> str` / `decrypt(value: str) -> str` usando Fernet e `ENCRYPTION_KEY`. |
| `shopee_auth.py` (existente) | O callback passa a abrir uma sessão async e fazer upsert na tabela após a troca de token, além de continuar retornando o JSON da Shopee como resposta. |
| `shopee_repository.py` | `get_shop_tokens(shop_id)`: busca a linha, decripta os campos, retorna os tokens — usado por consumidores futuros da API da Shopee. |
| `alembic/` | Diretório padrão do Alembic com a migration inicial criando `shopee_shops`. |

## Fluxo de dados

1. Shopee redireciona para `/auth/shopee/callback?code=...&shop_id=...`.
2. O endpoint assina e faz o POST para `/api/v2/auth/token/get` (lógica já existente, sem mudanças).
3. Com a resposta (`access_token`, `refresh_token`, `expire_in`), calcula `expires_at = now() + expire_in segundos`.
4. Criptografa `access_token` e `refresh_token`.
5. Faz upsert na tabela `shopee_shops` por `shop_id` (insere se novo, atualiza se já existia).
6. Retorna o JSON da resposta da Shopee, como já acontece hoje (contrato do endpoint não muda).

## Tratamento de erro

Se a escrita no banco falhar após o token exchange ter dado certo, o erro propaga como 500 padrão do FastAPI — sem retry nem fallback silencioso. Não há necessidade de resiliência extra nesta fase (uso interno, uma única loja); revisitar se/quando o multi-tenant justificar.

## Configuração

Novas variáveis de ambiente (adicionadas ao `.env.example`):
- `DATABASE_URL` — connection string do Postgres (Neon).
- `ENCRYPTION_KEY` — chave Fernet para criptografar os tokens em repouso.

Novas dependências (`pyproject.toml`): `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `cryptography`.

## Testes

O repositório não tem suite de testes automatizados hoje. Verificação nesta etapa é manual: repetir o teste de callback já feito anteriormente (com um `code`/`shop_id` reais do sandbox) e consultar a tabela `shopee_shops` no Neon para confirmar que a linha foi criada/atualizada corretamente e que os tokens decriptam de volta para os valores originais.
