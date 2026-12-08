# Painel operacional ABOA

O Painel Operacional ABOA é uma aplicação web criada para apoiar o dia a dia da ONG ABOA. Seu objetivo é centralizar o acompanhamento das doações e facilitar o controle das operações, oferecendo uma visão organizada dos registros para apoiar a rotina e a tomada de decisões.

O painel permite visualizar indicadores e gráficos, filtrar e consultar doações, acompanhar informações financeiras, registrar novas doações e, conforme o perfil de acesso, editar registros e administrar cadastros e usuários. Os dados operacionais são armazenados no Google Sheets, que funciona como fonte compartilhada para a aplicação. O arquivo Excel antigo não é utilizado pelo código.

## Recursos principais

- Visão geral das doações e gráficos de acompanhamento.
- Área financeira para analisar os registros monetários.
- Filtros para explorar os dados e uma tabela com os registros encontrados.
- Cadastro de novas doações e edição de registros existentes.
- Exclusão de doações restrita ao perfil Administrador.
- Administração de logins e de cadastros de polos, tipos de doação e categorias.
- Controle de acesso por usuário e senha.

## Tecnologias

| Tecnologia | Uso no projeto |
| --- | --- |
| Python | Linguagem da aplicação e implementação da lógica de negócio. |
| Streamlit | Interface web, páginas, formulários, filtros e componentes interativos. |
| Pandas | Leitura, transformação, filtragem e organização dos dados tabulares. |
| Plotly | Gráficos interativos do painel. |
| Google Sheets API | Leitura e gravação das doações, contas e cadastros no Google Sheets. |
| Google Auth | Autenticação da aplicação com a conta de serviço autorizada na planilha. |
| `hashlib` e `hmac` | Derivação e verificação segura de hashes de senha e assinatura de sessão. |
| `streamlit-cookies-controller` | Persistência do token de sessão no navegador. |

## Perfis de acesso

O painel possui dois perfis:

- **Usuário**: pode acessar a área Operação, consultar os dados e gráficos, cadastrar doações e editar doações existentes.
- **Administrador**: possui os recursos de Operação e, adicionalmente, pode excluir doações, acessar a área Admin, cadastrar e gerenciar logins e administrar os cadastros operacionais.

As permissões são verificadas também na camada de armazenamento, não apenas pela exibição ou ocultação de elementos na interface.

## Autenticação e proteção de senhas

As senhas não são gravadas em texto puro nem armazenadas como criptografia reversível. O sistema gera um **hash com salt aleatório**, usando PBKDF2-HMAC-SHA256 com 600.000 iterações. No login, a senha fornecida é derivada novamente e comparada com o hash guardado na aba `Logins`. Assim, o sistema pode verificar a senha sem armazenar seu valor original.

Os tokens de sessão são assinados com HMAC-SHA256 e expiram após 10 minutos. Configure `ABOA_SESSION_SECRET` com pelo menos 32 bytes para manter a chave de assinatura segura e estável entre reinicializações ou instâncias do serviço.

> A aba `Logins` contém hashes de senha. Embora não revelem diretamente as senhas, esses hashes e a planilha devem ser tratados como informação sensível. Restrinja o acesso à planilha e nunca compartilhe a chave JSON da conta de serviço ou a chave de sessão.

## Estrutura do projeto

- `app.py`: configura o Streamlit e conecta autenticação, páginas e dados.
- `functions/`: interface organizada por fluxo:
  - `authentication.py`: login, sessão e cookies.
  - `admin.py`: administração de acessos e catálogos.
  - `filters.py`: filtros de operação.
  - `donation_records.py` e `donation_entry.py`: tabela, edição, exclusão e cadastro.
  - `branding.py`: identidade visual e carregamento do logo.
- `charts/`: `overview.py` e `finance.py` renderizam os gráficos; `style.py` compartilha cores e estilo.
- `assets/theme.css`: estilos visuais do dashboard.
- `data/google_sheets.py`: configuração e cliente da API Google Sheets, sem guardar credenciais.
- `storage.py`: persistência, migração e operações de doações, catálogos e contas.
- `auth.py`: validação de credenciais e tokens de sessão.
- `tests/`: testes de autenticação e armazenamento.

## Configuração do Google Sheets

1. No Google Cloud Console, crie um projeto e habilite a **Google Sheets API**.
2. Crie uma conta de serviço e gere uma chave JSON. Guarde o arquivo fora do repositório; ele dá acesso de escrita à planilha.
3. Abra o JSON e copie o valor de `client_email`. Compartilhe a planilha com esse e-mail, concedendo permissão de **Editor**.
4. Configure o caminho local da chave. O dashboard já aponta para a planilha enviada; `ABOA_GOOGLE_SHEETS_ID` é opcional para substituir o documento.

No PowerShell:

```powershell
$env:ABOA_GOOGLE_CREDENTIALS_FILE = "C:\caminho\seguro\service-account.json"
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

O ID da planilha fornecida é `1cSphj7sGr5hhhrGaZ2zIgEmLkYJ3aEkuc3kp7o8DW1E`. Para defini-lo explicitamente:

```powershell
$env:ABOA_GOOGLE_SHEETS_ID = "1cSphj7sGr5hhhrGaZ2zIgEmLkYJ3aEkuc3kp7o8DW1E"
```

Para implantação que usa `st.secrets`, configure no arquivo `.streamlit/secrets.toml` (não adicione esse arquivo ao controle de versão):

```toml
ABOA_GOOGLE_SHEETS_ID = "1cSphj7sGr5hhhrGaZ2zIgEmLkYJ3aEkuc3kp7o8DW1E"
ABOA_GOOGLE_CREDENTIALS_JSON = '''{ "type": "service_account", ... JSON completo ... }'''
```

O dashboard prepara as abas `Doações`, `Logins`, `Polos`, `Tipos de Doação` e `Categorias`. Se a aba de doações ainda tiver os nomes de polo/tipo/categoria nas colunas, a inicialização cria os catálogos e migra essas referências para IDs. Também adiciona um ID estável para cada doação, usado para editar ou excluir o registro correto; essa coluna não aparece na tabela do dashboard. As operações de cadastro validam os IDs na aplicação; o Google Sheets não impõe constraints de chave estrangeira.

As leituras ficam em cache por até 10 segundos para evitar exceder a cota da API. Alterações feitas pelo dashboard invalidam o cache imediatamente.

Restrinja o compartilhamento da planilha: a aba `Logins` guarda hashes de senha, mas qualquer editor da planilha consegue ler esses hashes. Não compartilhe a chave JSON, não a envie pelo chat e não a salve no repositório.

## Contas de acesso

A aba `Logins` contém `Usuário`, `Senha` (hash) e `Permissão`. Senhas devem ter de 8 a 128 caracteres. **Sair** encerra a sessão imediatamente.

Após entrar, a navegação lateral mostra **Operação** e, somente para Administradores, **Admin**. Operação reúne visão geral, acompanhamento financeiro, tabela de doações e cadastro de novas doações. Na tabela, **Avançado** permite editar registros; somente Administradores podem excluí-los. A área Admin permite cadastrar logins, alterar senhas e excluir outros usuários, desde que reste ao menos um administrador, além de gerenciar cadastros operacionais.

Para criar o primeiro administrador, defina `ABOA_ADMIN_USERNAME` e `ABOA_ADMIN_PASSWORD` no ambiente. A senha deve ter pelo menos 8 caracteres; ela é armazenada como hash. A conta é criada uma única vez.

No PowerShell, depois de configurar a credencial Google:

```powershell
$env:ABOA_ADMIN_USERNAME = "ana.luiza"
$secure = Read-Host "Senha admin (mínimo 8 caracteres)" -AsSecureString
$env:ABOA_ADMIN_PASSWORD = [System.Net.NetworkCredential]::new("", $secure).Password
python -m streamlit run app.py
```

## Execução local

```powershell
python -m streamlit run app.py
```
