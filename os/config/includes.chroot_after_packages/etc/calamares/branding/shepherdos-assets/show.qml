import QtQuick 2.0;
import calamares.slideshow 1.0;
Presentation {
    id: presentation
    Timer { interval: 8000; running: presentation.activatedInCalamares; repeat: true; onTriggered: presentation.goToNextSlide() }
    Slide { Image { anchors.centerIn: parent; source: "slide1.png"; fillMode: Image.PreserveAspectFit; width: parent.width; height: parent.height } }
    Slide { Image { anchors.centerIn: parent; source: "slide2.png"; fillMode: Image.PreserveAspectFit; width: parent.width; height: parent.height } }
    Slide { Image { anchors.centerIn: parent; source: "slide3.png"; fillMode: Image.PreserveAspectFit; width: parent.width; height: parent.height } }
    Slide { Image { anchors.centerIn: parent; source: "slide4.png"; fillMode: Image.PreserveAspectFit; width: parent.width; height: parent.height } }
    function onActivate() { presentation.currentSlide = 0; }
    function onLeave() { }
}
