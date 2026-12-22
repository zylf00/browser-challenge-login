(() => {
  try {
    if (window.__webgl_patch) return;
    window.__webgl_patch = 1;
    const VENDOR = "Google Inc. (Intel)";
    const RENDERER = "ANGLE (Intel, Mesa Intel(R) UHD Graphics 620 (KBL GT2), OpenGL 4.6)";
    const patch = (proto) => {
      if (!proto) return;
      const gp = proto.getParameter;
      proto.getParameter = function (p) {
        if (p === 37445 || p === 7936) return VENDOR;
        if (p === 37446 || p === 7937) return RENDERER;
        return gp.apply(this, arguments);
      };
    };
    patch(window.WebGLRenderingContext && WebGLRenderingContext.prototype);
    patch(window.WebGL2RenderingContext && WebGL2RenderingContext.prototype);
  } catch (e) {}
})();
