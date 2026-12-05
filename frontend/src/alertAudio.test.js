import test from 'node:test';
import assert from 'node:assert/strict';
import {newAlertsAfter, speakAlert} from './alertAudio.js';

test('first poll is silent and new alerts are sorted without replaying earlier ones', () => {
  const alerts = [{id:5},{id:3},{id:4}];
  assert.deepEqual(newAlertsAfter(alerts, null), []);
  assert.deepEqual(newAlertsAfter(alerts, 3).map(item => item.id), [4,5]);
  assert.deepEqual(newAlertsAfter(alerts, 5), []);
});

test('announces the site with a local voice only', () => {
  const sent = [];
  const voice = {lang:'en-US', localService:true};
  globalThis.window = {speechSynthesis:{getVoices:() => [{lang:'en-US',localService:false}, voice], speak: text => sent.push(text)}, SpeechSynthesisUtterance:class {}};
  globalThis.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  assert.equal(speakAlert({site_name:'Construction Site'}), true);
  assert.equal(sent[0].text, 'There is a violation at Construction Site.');
  assert.equal(sent[0].voice, voice);
  window.speechSynthesis.getVoices = () => [{lang:'en-US',localService:false}];
  assert.equal(speakAlert({site_name:'Private site'}), false);
  assert.equal(sent.length, 1);
  delete globalThis.window;
  delete globalThis.SpeechSynthesisUtterance;
});
