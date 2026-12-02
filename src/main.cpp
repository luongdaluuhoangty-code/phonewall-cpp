#include "MainWindow.h"
#include "Net.h"

#include <QApplication>

int main(int argc, char *argv[])
{
    Net::init();
    QApplication app(argc, argv);
    QApplication::setApplicationName("PhoneWall");
    MainWindow w;
    w.show();
    return app.exec();
}
