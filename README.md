# Painel operacional ABOA

Dashboard Streamlit para acompanhar e registrar doações diretamente em uma planilha do Google Sheets. O Excel não é usado pelo código.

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

Há dois perfis: **Usuário** acessa o painel e registra doações; **Administrador** também pode cadastrar novos logins. A aba `Logins` contém `Usuário`, `Senha` (hash) e `Permissão`. Senhas têm de 8 a 128 caracteres. A sessão assinada permanece por 10 minutos, inclusive após atualizar a página; **Sair** encerra a sessão imediatamente. Configure `ABOA_SESSION_SECRET` com pelo menos 32 bytes para manter sessões válidas após reiniciar o servidor ou em múltiplas instâncias.

Após entrar, a navegação lateral mostra **Operação** e, somente para administradores, **Admin**. Operação reúne visão geral, acompanhamento financeiro, tabela de doações e cadastro de novas doações. Na tabela de doações, **Avançado** permite editar registros; a exclusão é exibida somente para administradores. Admin permite gerenciar logins e cadastros.

Para criar o primeiro administrador, defina `ABOA_ADMIN_USERNAME` e `ABOA_ADMIN_PASSWORD` no ambiente. A senha deve ter pelo menos 8 caracteres; ela é armazenada como hash. A conta é criada uma única vez.

No PowerShell, depois de configurar a credencial Google:

```powershell
$env:ABOA_ADMIN_USERNAME = "kaua.pereira"
$secure = Read-Host "Senha admin (mínimo 8 caracteres)" -AsSecureString
$env:ABOA_ADMIN_PASSWORD = [System.Net.NetworkCredential]::new("", $secure).Password
python -m streamlit run app.py
```

## Execução local

```powershell
python -m streamlit run app.py
```
