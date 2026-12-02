var ProbeConfig = {
  /* Hub address; must match scripts/dev_hub.sh or the NUC7 install. */
  hub: 'http://192.168.1.10:8080',

  /* Files served by the hub from KOKA_FIXTURES_DIR. */
  mp4_1080: '/fixtures/sample_1080.mp4',
  mp4_720: '/fixtures/sample_720.mp4',
  hls: '/fixtures/sample_hls/index.m3u8',
  vp9: '/fixtures/sample_vp9.webm',

  /* Set to an https:// URL to test TLS ciphers; empty string skips the test. */
  https: ''
};
