"""Drag the blue ball in KODA's reachable sector. Run with the koda interpreter."""
import math
import time
from functools import lru_cache

import glfw
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import torch

from policy import AXIS, LENS, DEG, FLOOR, HALF_AZ, MAX_R, MIN_R, ORIGIN, load, sample
from scene import Blink, ROOT, Scene

NAVY, MUTED, GOLD = "#13243a", "#a7b9ce", "#fec91b"


def camera(az, el, xyz, dist):
    cam = mj.MjvCamera()
    cam.azimuth, cam.elevation, cam.lookat[:], cam.distance = az, el, xyz, dist
    return cam


@lru_cache(None)
def font(size, bold=False):
    name = "segoeuib" if bold else "segoeui"
    return ImageFont.truetype(name+".ttf", size)


class Viewer:
    def __init__(self, window):
        self.win = window
        self.pi, self.s, self.blink = load(), Scene(), Blink()
        self.q = torch.zeros(7)
        self.angles = np.zeros(7)
        self.scene = mj.MjvScene(self.s.model, maxgeom=2000)
        self.opt, self.pert = mj.MjvOption(), mj.MjvPerturb()
        self.ctx = mj.MjrContext(self.s.model, mj.mjtFontScale.mjFONTSCALE_100)
        self.s.model.geom_group[self.s.ball_id] = 4
        self.s.model.vis.global_.fovy = 19.
        self.logo = Image.open(ROOT/"assets/ui/koda.png").convert("RGBA").resize((33,33), Image.Resampling.LANCZOS)
        glfw.set_window_icon(window, 1, self.logo)
        self.drag, self.auto, self.lines = None, False, False
        self.cam = camera(217, -10, (0,0,.4), 3.)
        self.face = camera(180, -4, (.08,0,.498), 1.10)
        self.reset()
        glfw.set_key_callback(window, self.key)
        glfw.set_scroll_callback(window, self.wheel)
        glfw.set_mouse_button_callback(window, self.mouse)
        glfw.set_cursor_pos_callback(window, self.motion)

    def reset(self):
        self.cam.azimuth, self.cam.elevation = 217, -10
        self.auto = False
        self.place(.92, .075, .335)

    def place(self, r, az, z):
        self.r = float(np.clip(r, MIN_R, MAX_R))
        self.az = float(np.clip(az, -HALF_AZ*DEG, HALF_AZ*DEG))
        lo = max(FLOOR, ORIGIN[2] - self.r*math.tan(15*DEG))
        self.z = float(np.clip(z, lo, ORIGIN[2]+self.r*math.tan(12*DEG)))
        self.ball = torch.tensor([ORIGIN[0]+self.r*math.cos(self.az),
                                  ORIGIN[1]+self.r*math.sin(self.az), self.z])

    def shuffle(self):
        x,y,z = sample(1, "cpu")[0].tolist()
        self.place(math.hypot(x-ORIGIN[0], y-ORIGIN[1]), math.atan2(y-ORIGIN[1], x-ORIGIN[0]), z)

    def key(self, win, key, scan, action, mods):
        if action != glfw.PRESS:
            return
        if key == glfw.KEY_ESCAPE:
            glfw.set_window_should_close(win, True)
        if key == glfw.KEY_SPACE:
            self.auto = not self.auto
            self.timer = 0.
        if key == glfw.KEY_R:
            self.auto = False
            self.shuffle()
        if key == glfw.KEY_F:
            self.auto = False
            self.place(1.72, self.az, FLOOR)
        if key == glfw.KEY_G:
            self.lines = not self.lines
        if key == glfw.KEY_HOME:
            self.reset()

    def wheel(self, win, dx, dy):
        self.auto = False
        self.place(self.r-.06*dy, self.az, self.z)

    def cursor(self):
        w,h = glfw.get_window_size(self.win)
        x,y = glfw.get_cursor_pos(self.win)
        return np.array([x*self.W/max(1,w), (1-y/max(1,h))*self.H])

    def project(self, pos):
        vec = np.asarray(pos)-self.eye
        return self.center+self.focal*(self.axes@vec)/(self.forward@vec)

    def mouse(self, win, button, action, mods):
        if action == glfw.RELEASE:
            self.drag = None
            return
        self.prev = p = self.cursor()
        if button == glfw.MOUSE_BUTTON_RIGHT:
            self.drag = "view"
        elif button == glfw.MOUSE_BUTTON_LEFT:
            center = self.project(self.ball)
            radius = self.focal*FLOOR / (self.forward@(self.ball.numpy()-self.eye))
            if np.linalg.norm(p-center) < radius+10:
                self.offset, self.drag, self.auto = center-p, "ball", False

    def motion(self, win, x, y):
        if not self.drag:
            return
        p = self.cursor()
        if self.drag == "view":
            dx,dy = p-self.prev
            self.cam.azimuth = np.clip(self.cam.azimuth-.18*dx, 138, 222)
            self.cam.elevation = np.clip(self.cam.elevation-.15*dy, -35, -2)
        else:
            # Intersect the pointer ray with a vertical cylinder of fixed depth.
            v = self.forward+((p+self.offset-self.center)/self.focal)@self.axes
            a,b = v[:2], self.eye[:2]-ORIGIN[:2]
            t = (-a@b-math.sqrt(max(0., (a@b)**2-(a@a)*(b@b-self.r**2))))/(a@a)
            x,y,z = self.eye+v*t
            self.place(self.r, math.atan2(y-ORIGIN[1], x-ORIGIN[0]), z)
        self.prev = p

    def tick(self, dt):
        if self.auto:
            self.timer -= dt
            if self.timer <= 0:
                self.start = np.array([self.r,self.az,self.z])
                self.shuffle()
                self.end = np.array([self.r,self.az,self.z])
                self.timer = 2.5
            u = min(1., (2.5-self.timer)/1.6)
            self.place(*(self.start + (self.end-self.start)*(u*u*(3-2*u))))
        self.q = self.pi.step(self.q, self.ball, dt)
        self.closure = self.blink.step(dt)
        self.s.set_pose(self.q.numpy(), self.ball.numpy(), self.closure)
        self.angles = self.s.data.qpos[self.s.indices]/DEG

    def render(self, viewport, cam, close=False):
        self.opt.geomgroup[4] = int(not close)
        mj.mjv_updateScene(self.s.model, self.s.data, self.opt, self.pert, cam,
                           mj.mjtCatBit.mjCAT_ALL, self.scene)
        if not close:
            c = mj.mjv_averageCamera(*self.scene.camera)
            self.eye, self.forward = c.pos.copy(), c.forward.copy()
            self.axes = np.array([np.cross(c.forward,c.up), c.up])
            self.center = np.array([viewport.width/2, viewport.bottom+viewport.height/2])
            self.focal = viewport.height*c.frustum_near/(c.frustum_top-c.frustum_bottom)
            if self.lines and not self.closure:
                for i,side in enumerate('AB'):
                    e = self.s.data.body(side+"_Gaze_Pitch")
                    rot = e.xmat.reshape(3,3)
                    start = e.xpos+rot@LENS[i]
                    axis = rot@AXIS[i]
                    stop = start + axis*max(.1, axis@(self.ball.numpy()-start))
                    g = self.scene.geoms[self.scene.ngeom]
                    mj.mjv_initGeom(g, mj.mjtGeom.mjGEOM_CAPSULE, np.zeros(3), np.zeros(3),
                                    np.eye(3).ravel(), np.array([.07,.64,.86,.65],np.float32))
                    mj.mjv_connector(g, mj.mjtGeom.mjGEOM_CAPSULE, .0015, start, stop)
                    g.category = mj.mjtCatBit.mjCAT_DECOR
                    self.scene.ngeom += 1
        mj.mjr_render(viewport, self.scene, self.ctx)


    def draw(self):
        self.W, self.H = w, h = glfw.get_framebuffer_size(self.win)
        if min(w,h) < 100:
            return
        panel = int(np.clip(w*.264, 260, min(430, (h-380)/.78)))
        width, height = w-panel, h-100
        self.cam.lookat[:] = [.59*self.r+.06, 0, .36+.10*(self.r-.82)]
        self.cam.distance = max(2.77+1.34*(self.r-.82), (1.04*self.r+.25)*height/width/.335)
        self.cam.distance += max(0., -self.cam.elevation-10)*.050
        self.render(mj.MjrRect(0,42,width,height), self.cam)
        # The front camera stays put while the head turns. Hide the target here.
        face_h = int(panel*.78)
        self.render(mj.MjrRect(width,h-58-face_h,panel,face_h), self.face, True)
        def blit(im,x,y):
            mj.mjr_drawPixels(np.asarray(im)[::-1].flatten(), None,
                              mj.MjrRect(x,y,*im.size), self.ctx)
        header = Image.new("RGB",(w,58),NAVY)
        header.paste(self.logo,(20,12),self.logo)
        d = ImageDraw.Draw(header)
        d.text((65,28),"KODA", GOLD, font(22,True), anchor="lm")
        d.text((150,28),"Ball tracking", "white", font(18,True), anchor="lm")
        d.ellipse((w-164,25,w-156,33), fill="#58e1b3")
        d.text((w-144,28),"POLICY LIVE", "white", font(13,True), anchor="lm")
        blit(header,0,h-58)
        footer = Image.new("RGB",(w,42),NAVY)
        d = ImageDraw.Draw(footer)
        msg = "Drag ball     /     Scroll for depth     /     Right drag to orbit     /     Home to reset"
        d.text((19,20),msg,MUTED,font(14),anchor="lm")
        d.text((w-20,20),("AUTO" if self.auto else "MANUAL")+"    •    SPACE to switch", GOLD,font(13,True),anchor="rm")
        blit(footer,0,0)
        sub = Image.new("RGB",(panel,height-face_h),"#1c304a")
        d = ImageDraw.Draw(sub)
        gap = min(38,(sub.height-118)/8)
        def label(x,y,s,col=MUTED,bold=False,anchor="lm"):
            d.text((x,y),s,col,font(14,bold),anchor=anchor)
        label(20,21,"BLUE BALL",GOLD,True)
        label(panel-20,21,"R   Random     F   Floor", "white",True,"rm")
        for j,(k,f) in enumerate([("Distance",f"{self.r:.2f} m"),("Height",f"{self.z:.2f} m"),
                                 ("Azimuth",f"{self.az/DEG:+.1f}°")]):
            label(20,47+j*gap,k)
            label(panel-20,47+j*gap,f,"white",True,"rm")
        top = 57+3*gap
        d.line((20,top-12,panel-20,top-12),fill="#39526e")
        label(20,top+8,"JOINTS",GOLD,True)
        label(panel-20,top+8,"G   Gaze axes","white",True,"rm")
        for j,(name,a) in enumerate(zip(("Neck yaw","Neck roll","Neck pitch","Left eye","Right eye"),(0,1,2,3,5))):
            y = top+34+j*gap
            value = f"{self.angles[a]:+.1f}°"
            if a>=3:
                value += f"   {self.angles[a+1]:+.1f}°"
            label(20,y,name)
            label(panel-20,y,value,"white",True,"rm")
        label(20,top+34+5*gap,"Eyes: yaw / pitch" if not self.closure else "Blink", MUTED if not self.closure else GOLD)
        blit(sub,width,42)


def main():
    torch.set_num_threads(1)
    if not glfw.init():
        raise RuntimeError("GLFW initialization failed")
    glfw.window_hint(glfw.SAMPLES, 4)
    screen = glfw.get_video_mode(glfw.get_primary_monitor()).size
    win = glfw.create_window(min(1340, screen.width-64), min(830, screen.height-100),
                             "KODA   |   Ball tracking   ·   MuJoCo", None, None)
    if not win:
        glfw.terminate()
        raise RuntimeError("Could not open a graphics window")
    glfw.set_window_size_limits(win, 940, 630, glfw.DONT_CARE, glfw.DONT_CARE)
    glfw.make_context_current(win)
    glfw.swap_interval(1)
    app = Viewer(win)
    last = time.perf_counter()
    try:
        while not glfw.window_should_close(win):
            now = time.perf_counter()
            app.tick(min(now-last,.05))
            last = now
            app.draw()
            glfw.swap_buffers(win)
            glfw.poll_events()
            time.sleep(max(0.,1/60-(time.perf_counter()-now)))
    finally:
        app.ctx.free()
        glfw.terminate()


if __name__ == "__main__":
    main()
