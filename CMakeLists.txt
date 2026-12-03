cmake_minimum_required(VERSION 3.21)
project(PhoneWall LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 REQUIRED COMPONENTS Widgets Network)

# FFmpeg (bản dựng sẵn: include/ + lib/ + bin/)
set(FFMPEG_DIR "" CACHE PATH "Thư mục FFmpeg (có include/ và lib/)")
find_path(FFMPEG_INCLUDE libavcodec/avcodec.h HINTS ${FFMPEG_DIR}/include)
find_library(AVCODEC_LIB avcodec HINTS ${FFMPEG_DIR}/lib)
find_library(AVUTIL_LIB avutil HINTS ${FFMPEG_DIR}/lib)
find_library(SWSCALE_LIB swscale HINTS ${FFMPEG_DIR}/lib)

add_executable(PhoneWall WIN32
    src/main.cpp
    src/Adb.cpp src/Adb.h
    src/Device.cpp src/Device.h
    src/VideoDecoder.cpp src/VideoDecoder.h
    src/Store.cpp src/Store.h
    src/MainWindow.cpp src/MainWindow.h
    src/Tools.cpp src/Tools.h
    src/UsbNet.cpp src/UsbNet.h
    src/Wifi.cpp src/Wifi.h
    src/SmartClick.cpp src/SmartClick.h
    src/Dialogs.cpp src/Dialogs.h
    src/CrashHandler.cpp src/CrashHandler.h
    src/Net.h
)
target_include_directories(PhoneWall PRIVATE ${FFMPEG_INCLUDE})
target_link_libraries(PhoneWall PRIVATE Qt6::Widgets Qt6::Network ${AVCODEC_LIB} ${AVUTIL_LIB} ${SWSCALE_LIB})
if(WIN32)
    target_link_libraries(PhoneWall PRIVATE ws2_32 dbghelp)
    target_compile_definitions(PhoneWall PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN _WINSOCK_DEPRECATED_NO_WARNINGS)
endif()
if(MSVC)
    target_compile_options(PhoneWall PRIVATE /utf-8 /W3 /Zi)
    target_link_options(PhoneWall PRIVATE /DEBUG /OPT:REF /OPT:ICF)   # có PhoneWall.pdb → crash_log ghi được tên hàm + dòng
endif()
