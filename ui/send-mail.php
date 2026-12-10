<?php
declare(strict_types=1);

/**
 * Minimal mail relay for the Hetzner API.
 *
 * DreamHost already sends Relay's mail through PHP's mail(); the API on
 * Hetzner has no MTA. Rather than store an SMTP password for a mailbox that
 * may not exist yet, the API signs each request with a secret held outside the
 * web root. The endpoint refuses anything else.
 *
 * This is a bridge, not the long-term mail path: when an SMTP account is set
 * in the API's .env, HOTM_MAIL_URL can be removed and this file ignored.
 */

header('Content-Type: application/json');
header('X-Robots-Tag: noindex');

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    http_response_code(405);
    echo json_encode(['error' => 'Method not allowed']);
    exit;
}

$secretFile = dirname(__DIR__) . '/hotm-mail-secret.txt';
$secret = is_file($secretFile) ? trim((string) file_get_contents($secretFile)) : '';
$provided = $_SERVER['HTTP_X_HOTM_MAIL_SECRET'] ?? '';

if ($secret === '' || !hash_equals($secret, $provided)) {
    http_response_code(403);
    echo json_encode(['error' => 'Forbidden']);
    exit;
}

$input = json_decode((string) file_get_contents('php://input'), true);
if (!is_array($input)) {
    http_response_code(400);
    echo json_encode(['error' => 'Invalid JSON']);
    exit;
}

$to = filter_var($input['to'] ?? '', FILTER_VALIDATE_EMAIL);
if ($to === false) {
    http_response_code(400);
    echo json_encode(['error' => 'Invalid recipient']);
    exit;
}

$subject = trim((string) ($input['subject'] ?? ''));
$body = (string) ($input['body'] ?? '');
if ($subject === '' || $body === '' || strlen($subject) > 200 || strlen($body) > 20000) {
    http_response_code(400);
    echo json_encode(['error' => 'Invalid message']);
    exit;
}

$from = 'no-reply@hotm.eclecity.net';
$headers = implode("\r\n", [
    'From: Here On The Map <' . $from . '>',
    'Reply-To: ' . $from,
    'MIME-Version: 1.0',
    'Content-Type: text/plain; charset=UTF-8',
    'X-Mailer: hotm-mail-relay',
]);

$ok = mail($to, $subject, $body, $headers, '-f' . $from);

http_response_code($ok ? 200 : 502);
echo json_encode(['ok' => (bool) $ok]);
