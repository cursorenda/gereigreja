"""UX compartilhada de exclusão de User; PROTECT continua sendo a autoridade."""
from django.contrib import messages
from django.db.models.deletion import ProtectedError
from django.http import HttpResponseRedirect
from django.urls import reverse


class ProtectedUserDeleteMixin:
    protected_user_message = (
        'Este usuário não pode ser excluído porque possui vínculos atuais ou históricos/auditoria. '
        'Desative a conta para impedir acesso. Se houver vínculo atual com Pessoa, '
        'a desvinculação deve ocorrer pelo fluxo próprio; ela não remove o histórico '
        'nem garante que a exclusão será permitida.'
    )

    def get_actions(self, request):
        actions = super().get_actions(request)
        # Política conservadora: User é excluído individualmente, após o preflight
        # nativo do Admin. Não existe lote com exclusões parcialmente concluídas.
        actions.pop('delete_selected', None)
        return actions

    def get_deleted_objects(self, objs, request):
        deleted, counts, permissions, protected = super().get_deleted_objects(objs, request)
        if protected:
            protected = [self.protected_user_message, *protected]
        return deleted, counts, permissions, protected

    def delete_view(self, request, object_id, extra_context=None):
        try:
            return super().delete_view(request, object_id, extra_context)
        except ProtectedError:
            # Uma referência pode surgir depois do preflight. O atomic nativo do
            # delete_view já foi revertido antes de apresentar a orientação.
            self.message_user(request, self.protected_user_message, messages.ERROR)
            return HttpResponseRedirect(reverse(
                f'{self.admin_site.name}:{self.opts.app_label}_{self.opts.model_name}_changelist',
                current_app=self.admin_site.name,
            ))
