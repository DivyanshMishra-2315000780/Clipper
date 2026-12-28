// Each hinged third of the video uses two textured triangles. Keep controls and captions in accessible DOM.
export function mount(canvas: HTMLCanvasElement, video: HTMLVideoElement, manual = false) {
  const gl = canvas.getContext('webgl', {
    alpha: true,
    antialias: true,
    failIfMajorPerformanceCaveat: !manual,
  });
  if (!gl) return;
  const render = gl.getExtension('WEBGL_debug_renderer_info');
  if (
    !manual &&
    render &&
    /swiftshader|llvmpipe|intel|microsoft basic/i.test(gl.getParameter(render.UNMASKED_RENDERER_WEBGL))
  )
    return;
  const program = gl.createProgram()!;
  function shader(kind: number, src: string) {
    const s = gl!.createShader(kind)!;
    gl!.shaderSource(s, src);
    gl!.compileShader(s);
    gl!.attachShader(program, s);
    gl!.deleteShader(s);
  }
  shader(
    gl.VERTEX_SHADER,
    `
    attribute vec2 p; varying vec2 uv; uniform mediump vec2 angle;
    uniform float side;
    uniform float spread;
    void main(){
      float u=(p.x+2.*side)/3.;
      uv=vec2(u,p.y)*.5+.5;
      float hinge=side*spread*.59+angle.x*.065;
      vec3 point=vec3(p.x*cos(hinge)/3.+side*(.6667+spread*.044),
                      p.y,p.x*sin(hinge)*.11+abs(side)*spread*.055);
      float depth=point.z+dot(point.xy,angle)*.022;
      gl_Position=vec4(point.xy*(1.05-.11*spread),depth,1.+depth);
    }`,
  );
  shader(
    gl.FRAGMENT_SHADER,
    `
    precision mediump float; varying vec2 uv; uniform sampler2D film; uniform mediump vec2 angle;
    void main(){
      vec3 rgb=texture2D(film,uv).rgb;
      float edge=dot(uv-.5,angle);
      gl_FragColor=vec4(rgb*(1.+edge*.19)+vec3(.02,.04,.05)*max(0.,edge),1.);
    }`,
  );
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return;
  }
  gl.useProgram(program);
  const attr = gl.getAttribLocation(program, 'p'),
    angle = gl.getUniformLocation(program, 'angle');
  const buffer = gl.createBuffer(),
    tex = gl.createTexture();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(attr);
  gl.vertexAttribPointer(attr, 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, 1);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  const side = gl.getUniformLocation(program, 'side'),
    spread = gl.getUniformLocation(program, 'spread');
  let id = 0,
    raf = 0,
    amount = 0;
  gl.clearColor(0.03, 0.035, 0.05, 1);
  function draw() {
    if (!gl || gl.isContextLost() || video.readyState < 2) return;
    gl.uniform2f(angle, Number(canvas.dataset.x || 0), Number(canvas.dataset.y || 0));
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, video);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform1f(spread, amount);
    for (const index of [-1, 1, 0]) {
      gl.uniform1f(side, index);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    canvas.hidden = false;
  }
  function animate() {
    const goal = canvas.dataset.split === 'true' ? 1 : 0;
    amount += (goal - amount) * 0.13;
    if (Math.abs(goal - amount) < 0.001) amount = goal;
    draw();
    if (amount !== goal) raf = requestAnimationFrame(animate);
  }
  const adjust = () => {
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(animate);
  };
  const observer = new MutationObserver(adjust);
  observer.observe(canvas, { attributes: true, attributeFilter: ['data-split', 'data-x', 'data-y'] });
  adjust();
  function tick() {
    draw();
    id = video.requestVideoFrameCallback(tick);
  }
  const lost = (event: Event) => {
    event.preventDefault();
    canvas.hidden = true;
  };
  const hide = () => {
    canvas.hidden = true;
  };
  canvas.addEventListener('webglcontextlost', lost);
  video.addEventListener('emptied', hide);
  video.addEventListener('seeked', draw);
  id = video.requestVideoFrameCallback(tick);
  return () => {
    observer.disconnect();
    cancelAnimationFrame(raf);
    video.cancelVideoFrameCallback(id);
    video.removeEventListener('emptied', hide);
    video.removeEventListener('seeked', draw);
    canvas.removeEventListener('webglcontextlost', lost);
    canvas.hidden = true;
    gl.deleteProgram(program);
    gl.deleteBuffer(buffer);
    gl.deleteTexture(tex);
  };
}
