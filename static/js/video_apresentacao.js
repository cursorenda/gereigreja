(function () {
    'use strict';

    const container = document.getElementById('video-apresentacao-player');
    const botao = document.getElementById('video-apresentacao-carregar');
    if (!container || !botao) return;

    container.classList.remove('d-none');
    botao.addEventListener('click', function () {
        const player = document.createElement('iframe');
        player.title = 'Vídeo de apresentação do Gereigreja';
        player.src = 'https://www.youtube-nocookie.com/embed/e-9pcBFOaOM';
        player.referrerPolicy = 'strict-origin-when-cross-origin';
        player.allow = 'encrypted-media; picture-in-picture; fullscreen';
        player.allowFullscreen = true;
        player.className = 'border-0';
        container.replaceChildren(player);
        player.focus();
    }, { once: true });
})();
