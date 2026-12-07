"""Contrato do template e navegação real, sem dependências novas da aplicação.

Para os cenários de navegador, aponte GEREIGREJA_PLAYWRIGHT_MODULE para um
Playwright já instalado e execute com core.settings_test. Edge usa perfil
temporário; HTML e capturas ficam fora do repositório.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from unittest import skipUnless

from django.test import Client, TestCase
from django.urls import reverse

from tests.test_contas import dados_registro


class RegistrationParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.steps = {}
        self.current_step = None
        self.forms = []
        self.buttons = []
        self.inputs = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.forms.append(attrs)
        if tag == 'fieldset':
            self.current_step = attrs.get('data-registration-step')
            self.steps[self.current_step] = []
        if tag in ('input', 'select'):
            self.inputs.append(attrs)
            if self.current_step is not None:
                self.steps[self.current_step].append(attrs.get('name'))
        if tag == 'button':
            self.buttons.append(attrs)

    def handle_endtag(self, tag):
        if tag == 'fieldset':
            self.current_step = None


class RegistroEtapasTemplateTests(TestCase):
    def test_tres_etapas_e_um_unico_post_com_csrf(self):
        response = self.client.get(reverse('contas:registrar') + '?origem=campanha-premium')
        parser = RegistrationParser(response.content.decode())
        self.assertEqual(parser.steps, {
            '0': ['primeiro_nome', 'ultimo_nome', 'email', 'senha', 'confirmar_senha'],
            '1': ['nome_fantasia_org'],
            '2': ['nome_igreja', 'tipo_igreja', 'estado_igreja', 'cidade_igreja', 'aceito_termos'],
        })
        self.assertEqual(len(parser.forms), 1)
        self.assertEqual(parser.forms[0]['method'], 'post')
        # Sem action: o navegador envia à URL atual, incluindo a query de origem.
        self.assertNotIn('action', parser.forms[0])
        self.assertTrue(any(item.get('name') == 'csrfmiddlewaretoken' for item in parser.inputs))
        self.assertEqual(sum(item.get('type') == 'submit' for item in parser.buttons), 1)
        for item in parser.buttons:
            if item['id'] in ('registration-back', 'registration-next'):
                self.assertEqual(item['type'], 'button')

    def test_erros_do_servidor_tem_destino_e_valores_preservados(self):
        for campo, valor in [('senha', '123'), ('nome_fantasia_org', ''), ('cidade_igreja', '123')]:
            with self.subTest(campo=campo):
                response = self.client.post(reverse('contas:registrar'), dados_registro(**{campo: valor}))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'id="id_{campo}-errors" data-server-error')
                self.assertContains(response, f'href="#id_{campo}" data-error-link')
                self.assertContains(response, 'value="Comunidade Nova"')
                parser = RegistrationParser(response.content.decode())
                termos = next(item for item in parser.inputs if item.get('name') == 'aceito_termos')
                self.assertIn('checked', termos)
                for item in parser.inputs:
                    if item.get('type') == 'password':
                        self.assertNotIn('value', item)

    def test_csrf_permanece_obrigatorio(self):
        response = Client(enforce_csrf_checks=True).post(reverse('contas:registrar'), dados_registro())
        self.assertEqual(response.status_code, 403)

    def test_fallback_sem_javascript_e_sem_armazenamento_de_senha(self):
        response = self.client.get(reverse('contas:registrar'))
        html = response.content.decode()
        self.assertNotIn('localStorage', html)
        self.assertNotIn('sessionStorage', html)
        self.assertContains(response, '<noscript>')
        self.assertNotIn('novalidate', RegistrationParser(html).forms[0])
        self.assertContains(response, 'aria-live="polite"')


@skipUnless(os.environ.get('GEREIGREJA_PLAYWRIGHT_MODULE') and shutil.which('node'),
            'Requer Node e um Playwright existente via GEREIGREJA_PLAYWRIGHT_MODULE.')
class RegistroEtapasBrowserTests(TestCase):
    def test_navegacao_validacao_responsividade_e_post_unico(self):
        with tempfile.TemporaryDirectory(prefix='gereigreja_registro_ui_') as directory:
            fixtures = Path(directory)
            (fixtures / 'cadastro.html').write_bytes(self.client.get(reverse('contas:registrar')).content)
            (fixtures / 'aprovacao.html').write_bytes(self.client.get(reverse('contas:aguardando_aprovacao')).content)
            for name, field, value in [('conta', 'senha', '123'), ('ministerio', 'nome_fantasia_org', ''), ('igreja', 'cidade_igreja', '123')]:
                response = self.client.post(reverse('contas:registrar'), dados_registro(**{field: value}))
                (fixtures / f'{name}.html').write_bytes(response.content)
            environment = dict(os.environ, GEREIGREJA_REGISTRO_FIXTURES=directory,
                               GEREIGREJA_REGISTRO_ROOT=str(Path(__file__).resolve().parents[1]))
            result = subprocess.run([shutil.which('node'), '-'], input=BROWSER_SCRIPT,
                                    encoding='utf-8', capture_output=True, env=environment, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['posts'], 1)
            self.assertEqual(report['errors'], [])
            self.assertEqual(report['viewports'], [1280, 390, 320])


BROWSER_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const { chromium } = require(process.env.GEREIGREJA_PLAYWRIGHT_MODULE);
(async () => {
    let posts = 0;
    let payload;
    let postUrl;
    const errors = [];
    const server = http.createServer((req, res) => {
        const url = new URL(req.url, 'http://localhost');
        if (req.method === 'POST') {
            posts++;
            postUrl = url;
            let body = '';
            req.on('data', chunk => { body += chunk; });
            req.on('end', () => {
                payload = new URLSearchParams(body);
                setTimeout(() => { res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'}); res.end('<h1>Cadastro recebido</h1>'); }, 100);
            });
            return;
        }
        const css = {'/static/css/styles.css': 'styles.css', '/static/css/design_system.css': 'design_system.css'};
        if (css[url.pathname]) {
            res.writeHead(200, {'Content-Type': 'text/css'});
            res.end(fs.readFileSync(path.join(process.env.GEREIGREJA_REGISTRO_ROOT, 'static/css', css[url.pathname])));
            return;
        }
        const fixtures = {'/erro-conta': 'conta', '/erro-ministerio': 'ministerio', '/erro-igreja': 'igreja', '/aprovacao': 'aprovacao'};
        const fixture = fixtures[url.pathname] || 'cadastro';
        res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'});
        res.end(fs.readFileSync(path.join(process.env.GEREIGREJA_REGISTRO_FIXTURES, fixture + '.html')));
    });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const base = 'http://127.0.0.1:' + server.address().port;
    let browser;
    try {
        browser = await chromium.launch({headless: true, channel: 'msedge'});
        const context = await browser.newContext({viewport: {width: 1280, height: 1000}, locale: 'pt-BR'});
        await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort());
        const page = await context.newPage();
        page.on('pageerror', error => errors.push(error.message));
        const current = () => page.locator('[data-registration-step]:visible').getAttribute('data-registration-step');
        await page.goto(base + '/contas/registrar/?origem=campanha-premium');
        assert.equal(await current(), '0');
        if (process.env.GEREIGREJA_REGISTRO_CAPTURES) {
            fs.mkdirSync(process.env.GEREIGREJA_REGISTRO_CAPTURES, {recursive:true});
            await page.screenshot({path:path.join(process.env.GEREIGREJA_REGISTRO_CAPTURES, 'desktop-conta.png'), fullPage:true});
        }
        await page.locator('#registration-next').click();
        assert.equal(await current(), '0');
        assert.equal(await page.locator(':focus').getAttribute('name'), 'primeiro_nome');
        for (const [name, value] of Object.entries({primeiro_nome:'João', ultimo_nome:'Silva', email:'joao@example.com', senha:'Forte!Cadastro973$', confirmar_senha:'Diferente'})) {
            await page.locator('[name="' + name + '"]').fill(value);
        }
        await page.locator('#registration-next').click();
        assert.equal(await current(), '0');
        assert.equal(await page.locator(':focus').getAttribute('name'), 'confirmar_senha');
        await page.locator('[name="confirmar_senha"]').fill('Forte!Cadastro973$');
        await page.locator('[name="confirmar_senha"]').press('Enter');
        assert.equal(await current(), '1');
        assert.equal(await page.locator(':focus').textContent(), 'Seu Ministério');
        await page.keyboard.press('Tab');
        assert.equal(await page.locator(':focus').getAttribute('name'), 'nome_fantasia_org');
        assert.notEqual(await page.locator(':focus').evaluate(el => getComputedStyle(el).outlineStyle), 'none');
        await page.locator('#registration-back').click();
        assert.equal(await page.locator('[name="email"]').inputValue(), 'joao@example.com');
        assert.equal(await page.locator('[name="senha"]').inputValue(), 'Forte!Cadastro973$');
        await page.locator('#registration-next').click();
        await page.locator('#registration-next').click();
        assert.equal(await current(), '1');
        await page.locator('[name="nome_fantasia_org"]').fill('Ministério Vida');
        await page.locator('#registration-next').click();
        assert.equal(await current(), '2');
        assert.equal(posts, 0);
        await page.locator('[name="nome_igreja"]').fill('Comunidade Esperança');
        await page.locator('[name="tipo_igreja"]').selectOption('independente');
        await page.locator('[name="estado_igreja"]').selectOption('SP');
        await page.locator('[name="cidade_igreja"]').fill('São Paulo');
        await page.locator('#registration-submit').click();
        assert.equal(posts, 0);
        assert.equal(await page.locator(':focus').getAttribute('name'), 'aceito_termos');
        await page.locator('[name="aceito_termos"]').check();
        await page.locator('#registration-back').click();
        await page.locator('#registration-next').click();
        assert.equal(await page.locator('[name="cidade_igreja"]').inputValue(), 'São Paulo');
        assert.equal(await page.locator('[name="aceito_termos"]').isChecked(), true);
        for (const width of [1280, 390, 320]) {
            await page.setViewportSize({width, height: 1000});
            assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
            for (const marker of await page.locator('.registration-step-number').all()) {
                const bounds = await marker.boundingBox();
                assert.ok(bounds.width >= 24 && Math.abs(bounds.width - bounds.height) < 1);
            }
            for (const control of await page.locator('fieldset:visible .form-control, fieldset:visible .form-select, .registration-actions button:visible').all()) {
                assert.ok((await control.boundingBox()).height >= 44);
            }
            if (process.env.GEREIGREJA_REGISTRO_CAPTURES && width === 390) {
                await page.screenshot({path:path.join(process.env.GEREIGREJA_REGISTRO_CAPTURES, 'mobile-igreja.png'), fullPage:true});
            }
        }
        // Dois pedidos de envio no mesmo ciclo: só o primeiro pode navegar.
        await Promise.all([
            page.waitForResponse(response => response.request().method() === 'POST'),
            page.locator('form').evaluate(form => { form.requestSubmit(); form.requestSubmit(); }),
        ]);
        await page.getByRole('heading', {name:'Cadastro recebido'}).waitFor();
        assert.equal(posts, 1);
        assert.equal(postUrl.searchParams.get('origem'), 'campanha-premium');
        assert.ok(payload.get('csrfmiddlewaretoken'));
        assert.equal(payload.get('nome_fantasia_org'), 'Ministério Vida');
        assert.equal(payload.get('nome_igreja'), 'Comunidade Esperança');
        assert.equal(payload.get('senha'), 'Forte!Cadastro973$');
        await page.goBack();
        assert.match(await page.locator('#registration-status').textContent(), /^Etapa /);
        assert.equal(await page.locator('form').getAttribute('aria-busy'), null);
        assert.equal(await page.locator('#registration-submit').isDisabled(), false);
        for (const [name, step, field] of [['conta','0','senha'], ['ministerio','1','nome_fantasia_org'], ['igreja','2','cidade_igreja']]) {
            await page.goto(base + '/erro-' + name);
            assert.equal(await current(), step);
            assert.equal(await page.locator('[name="' + field + '"]').getAttribute('aria-invalid'), 'true');
            await page.locator('[data-error-link][href="#id_' + field + '"]').click();
            assert.equal(await page.locator(':focus').getAttribute('name'), field);
        }
        await page.goto(base + '/aprovacao');
        await page.getByRole('heading', {name: 'Cadastro recebido', exact: true}).waitFor();
        assert.equal(await page.locator('#onboarding-assistente').count(), 0);
        assert.equal(await page.locator('body').textContent().then(text => text.includes('joao@example.com')), false);
        if (process.env.GEREIGREJA_REGISTRO_CAPTURES) {
            await page.screenshot({path:path.join(process.env.GEREIGREJA_REGISTRO_CAPTURES, 'aprovacao.png'), fullPage:true});
        }
        const nojs = await browser.newContext({javaScriptEnabled: false});
        await nojs.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort());
        const fallback = await nojs.newPage();
        await fallback.goto(base + '/contas/registrar/');
        assert.equal(await fallback.locator('fieldset:visible').count(), 3);
        assert.equal(await fallback.locator('#registration-submit').isVisible(), true);
        await nojs.close();
        assert.deepEqual(errors, []);
        console.log(JSON.stringify({posts, errors, viewports:[1280,390,320]}));
    } finally {
        if (browser) await browser.close();
        await new Promise(resolve => server.close(resolve));
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
