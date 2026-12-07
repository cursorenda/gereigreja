"""Worker 8AB sem ciclo de vida, conexão ou operação persistente habilitados."""
from .adaptadores_coordenacao_offline import ContratoDjango8T, ExecucaoRealBloqueada


def ambiente_filho_worker(environ):
    """Somente preparação no limite do subprocesso; não altera o pai.

    O DJANGO_SETTINGS_MODULE herdado é omitido, não aceito como settings válido.
    A seleção explícita protegida ocorre dentro do filho pelo inicializador 8U,
    após as guardas e antes de setup. Overrides libpq continuam sendo recusados.
    """
    from homologar_assinatura_existente import ambiente_filho
    return ambiente_filho(environ)


class Worker8TPreparado:
    contrato = ContratoDjango8T()

    def exigir_conexao_atestada(self, conexao, atestado):
        return self.contrato.exigir_conexao_atestada(conexao, atestado)

    def validar_descartavel(self, primeira, confirmacao, *, ids=(1, 1, 1)):
        """Só teste de entradas já fornecidas; sem prompt, usuário ou gravação.

        A dupla entrada oculta operacional e o login permanecem interditados.
        O inicializador 8U instala as guardas antes do setup e não abre banco.
        """
        if (not isinstance(ids, tuple) or len(ids) != 3
                or any(type(value) is not int or value != 1 for value in ids)):
            raise ExecucaoRealBloqueada('Escopo do worker divergente.')
        from .preflight_senha_homologacao import InicializacaoSenhaProtegida
        with InicializacaoSenhaProtegida() as ready:
            result = ready.validar_dupla(primeira, confirmacao)
            return {'validacao': result, 'inicializacao': ready.diagnostico(),
                    'operacao_persistente': False}

    def solicitar_senha(self):
        raise ExecucaoRealBloqueada('Entrada operacional não autorizada nesta etapa.')

    def executar(self):
        # Sem parâmetro, env ou arquivo que permita habilitar esta operação.
        raise ExecucaoRealBloqueada('Senha e autenticação operacionais permanecem bloqueadas.')
