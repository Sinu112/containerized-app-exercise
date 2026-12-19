'use strict';

const assert = require('node:assert/strict');
const { test } = require('node:test');
const { File } = require('node:buffer');
const { createApp, cameraStream, deferred, desktop } = require('./app-harness.cjs');

function assertNoPicker(app) {
  assert.equal(app.node('#photo').clickCount, 0);
  assert.equal(app.node('#phone-photo').clickCount, 0);
}

test('desktop Take a photo opens the webcam without either file chooser', async () => {
  const app = await createApp();
  await app.node('#phone-camera').click();
  assert.equal(app.mediaCalls.length, 1);
  assert.equal(app.mediaCalls[0].audio, false);
  assert.equal(app.node('#camera').srcObject, app.stream);
  assert.equal(app.node('#camera-panel').hidden, false);
  assertNoPicker(app);
});

test('Android, iPhone and both iPad identifiers use the native capture input', async t => {
  const devices = [
    ['Android', { userAgent: 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/130 Mobile Safari/537.36', platform: 'Linux armv8l', maxTouchPoints: 5 }],
    ['iPhone', { userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)', platform: 'iPhone', maxTouchPoints: 5 }],
    ['iPad', { userAgent: 'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)', platform: 'iPad', maxTouchPoints: 5 }],
    ['iPad desktop mode', { ...desktop, maxTouchPoints: 5 }]
  ];
  for (const [name, device] of devices) await t.test(name, async () => {
    const app = await createApp({ device });
    await app.node('#phone-camera').click();
    assert.equal(app.node('#phone-photo').clickCount, 1);
    assert.equal(app.node('#phone-photo').getAttribute('capture'), 'environment');
    assert.equal(app.node('#photo').clickCount, 0);
    assert.equal(app.mediaCalls.length, 0);
  });
});

test('touchscreen Windows and a narrow desktop still open the webcam', async t => {
  for (const [name, options] of [
    ['touchscreen Windows', { device: { userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)', platform: 'Win32', maxTouchPoints: 10 } }],
    ['narrow desktop', { width: 390 }]
  ]) await t.test(name, async () => {
    const app = await createApp(options);
    await app.node('#phone-camera').click();
    assert.equal(app.mediaCalls.length, 1);
    assertNoPicker(app);
  });
});

test('Choose a photo remains a regular upload and waits for explicit submission', async () => {
  const app = await createApp();
  await app.node('#choose-photo').click();
  assert.equal(app.node('#photo').clickCount, 1);
  assert.equal(app.node('#phone-photo').clickCount, 0);
  assert.equal(app.mediaCalls.length, 0);
  app.node('#photo').files = [new File(['image'], 'report.jpg', { type: 'image/jpeg' })];
  await app.node('#photo').fire('change');
  assert.equal(app.node('#selected-file').hidden, false);
  assert.equal(app.node('#submit').disabled, false);
  assert.equal(app.posts().length, 0);
  await app.node('#upload-form').fire('submit');
  assert.equal(app.posts().length, 1);
  assert.equal(app.posts()[0].body.get('source'), 'upload');
});

test('camera failures show an error and never fall back to a file chooser', async t => {
  const failure = name => () => Promise.reject(Object.assign(new Error(name), { name }));
  for (const [name, options, requests] of [
    ['insecure context', { secure: false }, 0],
    ['unsupported browser', { mediaAvailable: false }, 0],
    ['permission denied', { getUserMedia: failure('NotAllowedError') }, 1],
    ['no camera', { getUserMedia: failure('NotFoundError') }, 1]
  ]) await t.test(name, async () => {
    const app = await createApp(options);
    await app.node('#phone-camera').click();
    assert.equal(app.mediaCalls.length, requests);
    assert.equal(app.node('#camera-panel').hidden, true);
    assert.equal(app.node('#status').hidden, false);
    assert.equal(app.node('#status').classList.contains('error'), true);
    assertNoPicker(app);
  });
});

test('Close camera, pagehide and hiding the page stop every active media track', async t => {
  for (const name of ['close', 'pagehide', 'hidden']) await t.test(name, async () => {
    const app = await createApp();
    await app.node('#phone-camera').click();
    if (name === 'close') await app.node('#stop-camera').click();
    if (name === 'pagehide') await app.window.fire('pagehide');
    if (name === 'hidden') { app.document.hidden = true; await app.document.fire('visibilitychange'); }
    assert.ok(app.stream.tracks.every(track => track.stops === 1));
    assert.equal(app.node('#camera').srcObject, null);
    assert.equal(app.node('#camera-panel').hidden, true);
  });
});

test('cancelling a pending camera request stops a stream that resolves late', async t => {
  for (const name of ['close', 'pagehide']) await t.test(name, async () => {
    const pending = deferred();
    const app = await createApp({ getUserMedia: () => pending.promise });
    const start = app.node('#phone-camera').click();
    assert.equal(app.mediaCalls.length, 1);
    assert.equal(app.node('#camera-panel').hidden, false);
    assert.equal(app.node('#camera').hidden, true);
    assert.equal(app.node('#stop-camera').disabled, false);
    assert.equal(app.node('#capture').disabled, true);
    if (name === 'close') await app.node('#stop-camera').click();
    else await app.window.fire('pagehide');
    const lateStream = cameraStream();
    pending.resolve(lateStream);
    await start;
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(lateStream.tracks.every(track => track.stops === 1));
    assert.equal(app.node('#camera').srcObject, null);
    assert.equal(app.node('#camera-panel').hidden, true);
    assertNoPicker(app);
  });
});

test('a pending video preview cannot capture and can be cancelled cleanly', async () => {
  const app = await createApp();
  const playing = deferred();
  app.node('#camera').play = () => playing.promise;
  const start = app.node('#phone-camera').click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(app.node('#camera').srcObject, app.stream);
  assert.equal(app.node('#capture').disabled, true);
  // Dispatch directly too: the application guard must reject premature events.
  await app.node('#capture').fire('click');
  assert.equal(app.node('#selected-file').hidden, true);
  await app.node('#stop-camera').click();
  playing.resolve();
  await start;
  assert.ok(app.stream.tracks.every(track => track.stops === 1));
  assert.equal(app.node('#camera').srcObject, null);
  assert.equal(app.node('#camera-panel').hidden, true);
  assert.equal(app.posts().length, 0);
});

test('capturing a webcam frame selects it and uploads only after Read this report', async () => {
  const app = await createApp();
  await app.node('#phone-camera').click();
  await app.node('#capture').click();
  assert.ok(app.stream.tracks.every(track => track.stops === 1));
  assert.equal(app.node('#camera-panel').hidden, true);
  assert.equal(app.node('#selected-file').hidden, false);
  assert.equal(app.node('#selected-name').textContent, 'camera-report.jpg');
  assert.equal(app.node('#submit').disabled, false);
  assert.equal(app.posts().length, 0);
  await app.node('#upload-form').fire('submit');
  assert.equal(app.posts().length, 1);
  assert.equal(app.posts()[0].body.get('source'), 'camera');
  assert.equal(app.posts()[0].body.get('photo').type, 'image/jpeg');
  assert.equal(app.node('#selected-file').hidden, true);
});
