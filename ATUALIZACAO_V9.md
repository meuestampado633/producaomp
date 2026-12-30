# MP Gestão Inteligente V9 — Estoque, costura e produção

**Base:** versão V8. Atualização incremental para o mesmo serviço do Railway e mesmo volume. Não inclui arquivo de banco, dados reais ou credenciais.

## Atualização segura

1. Antes do commit, faça backup do volume existente pelo Railway; se não estiver disponível, no Console do serviço execute `python backup.py --destino /data/backups`. Guarde também uma cópia externa privada do backup.
2. Extraia o ZIP em uma pasta nova. No GitHub, abra o repositório **meuestampado633/producaomp**, na branch **main**. Em **Add file → Upload files**, envie os arquivos e pastas extraídos na raiz do repositório (não envie o ZIP).
3. Confira a presença dos arquivos `app.py`, `db.py`, `Dockerfile`, `v9_ops.py` e das pastas `static` e `tests`. Em especial, `static/v9.js`, `static/v9.css` e `static/index.html` precisam estar atualizados. Os arquivos V7/V8 também foram atualizados para retirar a gestão do Mercado Livre.
4. Faça o commit: **Atualização MP V9 - estoque e costura**.
5. No Railway, abra o serviço já conectado ao GitHub, acompanhe a implantação e aguarde o estado Online. O Dockerfile continua usando `python start_railway.py`. Mantenha o volume montado em `/data`, as mesmas variáveis de ambiente e o mesmo banco.
6. Acesse o endereço habitual e pressione Ctrl+F5. Confira os pedidos antigos, imagens, pagamentos, IA e Olist. Cadastre inicialmente um produto de teste e verifique as funções descritas abaixo antes de cadastrar o estoque real.

**Não** recrie o serviço, volume, banco ou administrador. A migração adiciona tabelas e colunas de forma idempotente. Em caso de falha, envie os logs, não apague a base. Não retroceda para uma versão anterior e continue operando estoque sem antes verificar o backup: a V8 não registra as movimentações da V9.

## O que mudou

### 1. Mercado Livre
- Removido do menu, dashboard, integrações e rotas de gestão/sincronização.
- Os dados antigos do módulo não são apagados do SQLite; ficam preservados no histórico legado, sem uso operacional.
- A integração Olist permanece disponível para o fluxo fiscal opcional. A IA, licitações, anexos e financeiro permanecem.

### 2. Gestão de Estoque
- Cadastro por variante: Item, Modelo, Cor, Tamanho e Quantidade inicial.
- Administrador pode cadastrar, editar identificação, ativar/inativar e registrar entradas e saídas com motivo. Todos os usuários autorizados podem consultar o saldo e os movimentos.
- Em Novo Pedido, use **Adicionar do estoque**. Selecione a variante e quantidade. O cadastro manual e o preenchimento por IA também são vinculados automaticamente quando modelo, cor e tamanho correspondem a uma única variante ativa. Se houver mais de uma variante com os mesmos identificadores, escolha explicitamente usando o botão.
- A baixa ocorre **na confirmação do salvamento do pedido**, em uma transação de banco. Estoque insuficiente impede o salvamento completo, com indicação da variante e saldo. Não existe saldo negativo.
- Editar quantidade ajusta apenas a diferença; remover item já baixado devolve o saldo. Arquivar, concluir ou excluir das listas NÃO devolve automaticamente o estoque.
- Um pedido personalizado cujo produto não está cadastrado no estoque pode continuar a ser registrado sem baixa. As variantes antigas e não movimentadas não são debitadas retroativamente: comece pelo saldo físico atual.
- Orçamentos não reservam nem dão baixa. A baixa é feita quando o orçamento origina um pedido (inclusive ao confirmar a entrada).
- Cada movimento registra data, usuário, quantidade, saldo e motivo. Em correções manuais use Entrada/saída.

### 3. Produção da Costura
- Administrador cadastra as variantes da costura; colaboradores registram quantidade, produto, data, responsável e observações.
- O vínculo a uma variante do estoque é opcional. Quando vinculado, a quantidade produzida soma automaticamente ao estoque. Deixe sem vínculo se a costura for apenas uma etapa de um pedido já baixado.
- Relatórios: hoje, últimos 7 dias, últimos 30 dias e período personalizado (até 731 dias); gráfico por dia, totais por variante, lançamentos detalhados e exportação CSV.
- Lançamentos errados podem ser anulados por administrador com motivo. Se vinculados ao estoque, o estorno é condicionado à disponibilidade das peças, para impedir saldo negativo.

### 4. Pedidos
- Na produção, substituídos os filtros De/Até por Status de pagamento: Pendente, Parcial, Pago. As demais listas mantêm seus filtros de data.
- Lista de produção com miniatura da primeira arte anexada, sem coluna progresso. Checklist detalhado de produção mantido dentro do pedido.
- Alternância Lista/Janelas (cartões), sem perder os filtros.
- Dentro do pedido, **Gerar OP + orçamento** baixa o PDF comercial e abre a impressão da OP. Estão disponíveis também os botões individuais **Imprimir só OP** e **Baixar orçamento PDF**.
- O PDF comercial apresenta artes, quantidades, preços e condições comerciais. Informe os preços unitários antes de enviar ao cliente. Se o pedido veio de um orçamento anterior, o PDF utiliza o orçamento contratado para preservar os valores; não cria uma venda duplicada.

### 5. Arquivados
- Administrador pode excluir um registro ou todos os pedidos e orçamentos arquivados, mediante confirmação digitada.
- Excluir todos abrange **todos os arquivados**, não apenas a página ou filtro atual.
- A exclusão é lógica: o registro sai das listas, sem restaurar estoque ou apagar dados contábeis, pagamentos, anexos e trilha de auditoria. A consulta histórica por administrador permanece acessível a partir de referências e relatórios financeiros. Essa proteção evita distorcer períodos anteriores.

## Validação

- 27 testes automatizados de API com SQLite isolado passaram: fluxo anterior, permissões, migração, estoque, transações, PDF, pagamento, costura, CSV, arquivamento e remoção do módulo Mercado Livre.
- Teste real de migração de um banco gerado pelo código V8 para V9: pedido, valor, login e quantidade anterior preservados, sem baixa retroativa.
- Validação de sintaxe JavaScript e testes Node de renderização simulada passaram. A interface completa ainda deve ser conferida no navegador após implantação.
- Nenhum dado real foi alterado nem houve implantação no Railway durante a preparação do pacote.
