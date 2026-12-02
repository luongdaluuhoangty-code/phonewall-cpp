#include "CrashHandler.h"
#include "MainWindow.h"
#include "Net.h"

#include <QApplication>

int main(int argc, char *argv[])
{
    Net::init();
    QApplication app(argc, argv);
    CrashHandler::install();
    QApplication::setApplicationName("PhoneWall");
    MainWindow w;
    w.show();
    return app.exec();
}
