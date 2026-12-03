var ProbeConfig = {
  /* Hub address; must match scripts/dev_hub.sh or the NUC7 install. */
  hub: 'http://192.168.1.10:8080',

  /* Files served by the hub from KOKA_FIXTURES_DIR. */
  mp4_1080: '/fixtures/sample_1080.mp4',
  mp4_720: '/fixtures/sample_720.mp4',
  hls: '/fixtures/sample_hls/index.m3u8',
  two_audio: '/fixtures/sample_two_audio.mp4',
  vp9_video: '/fixtures/sample_vp9_video.webm',
  vp9: '/fixtures/sample_vp9.webm',

  /* Set to an https:// URL to test TLS; empty string skips the test.
     Set httpsExpectFail=true only for an endpoint that offers AES-256-GCM
     alone: then a failed handshake is the expected PASS. */
  https: '',
  httpsExpectFail: false
};
