"""Exercise the first-use guide without consuming the user's first run."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from koda_view import ControlsGuide, View, surface


def test():
    C.QCoreApplication.setAttribute(Qt.AA_UseDesktopOpenGL)
    surface()
    app=W.QApplication(sys.argv)
    view=View()
    host=W.QWidget.createWindowContainer(view)
    host.setAttribute(Qt.WA_ShowWithoutActivating)
    host.setWindowOpacity(.01)
    host.resize(850,550)
    host.show()
    try:
        QTest.qWait(450)
        assert view.isValid() and view.frames
        assert view.guide is None and not view.guide_timer.isActive()
        with TemporaryDirectory() as folder:
            def prefs(name):
                return C.QSettings(str(Path(folder)/(name+'.ini')),C.QSettings.IniFormat)
            view.show_controls_once(prefs('startup'))
            QTest.qWait(250)
            initial=view.grabFramebuffer()
            rect=view.guide.rect
            assert rect.width()==ControlsGuide.width and view.guide_timer.isActive()
            assert prefs('startup').value(ControlsGuide.key,False,type=bool)
            # The card's inner margin must be painted over the blue background.
            sample=((rect.topLeft()+C.QPointF(9,20))*view.devicePixelRatio()).toPoint()
            assert initial.pixelColor(sample).red()>240
            if '--snapshot' in sys.argv:
                filename=sys.argv[sys.argv.index('--snapshot')+1]
                assert initial.save(filename)
            QTest.qWait(260)
            assert initial!=view.grabFramebuffer()
            view.guide.duration_ms=1
            QTest.qWait(160)
            assert not view.guide_timer.isActive() and view.guide is not None
            before=view.cam.azimuth
            QTest.mouseClick(view,Qt.LeftButton,pos=rect.center().toPoint())
            QTest.qWait(100)
            assert view.cam.azimuth==before and view.guide is None
            assert not view.guide_timer.isActive() and view.grabFramebuffer()!=initial
            view.show_controls_once(prefs('startup'))
            assert view.guide is None
            view.show_controls_once(prefs('wheel'))
            QTest.qWait(120)
            dist=view.cam.distance
            wheel=G.QWheelEvent(C.QPointF(100,100),C.QPointF(100,100),C.QPoint(),C.QPoint(0,120),
                                Qt.NoButton,Qt.NoModifier,Qt.ScrollUpdate,False)
            app.sendEvent(view,wheel)
            assert view.guide is None and view.cam.distance<dist
            view.show_controls_once(prefs('drag'))
            QTest.qWait(120)
            QTest.mousePress(view,Qt.LeftButton,pos=C.QPoint(20,20))
            QTest.mouseMove(view,C.QPoint(45,45))
            QTest.mouseRelease(view,Qt.LeftButton,pos=C.QPoint(45,45))
            assert view.guide is None and view.cam.azimuth!=before
            target=view.cam.lookat.copy()
            view.show_controls_once(prefs('pan'))
            QTest.qWait(120)
            QTest.mousePress(view,Qt.RightButton,pos=C.QPoint(20,20))
            QTest.mouseMove(view,C.QPoint(30,40))
            QTest.mouseRelease(view,Qt.RightButton,pos=C.QPoint(30,40))
            assert view.guide is None and (view.cam.lookat!=target).any()
            print('PASS first-use viewport guide, animation, persistence, dismiss, zoom, rotation and pan')
    finally:
        view.shutting_down=True
        view.release()
        host.close()
        host.deleteLater()
        app.sendPostedEvents(None,C.QEvent.DeferredDelete)
        app.processEvents()


if __name__=='__main__':test()
