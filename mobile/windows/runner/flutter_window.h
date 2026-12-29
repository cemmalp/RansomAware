#ifndef RUNNER_FLUTTER_WINDOW_H_
#define RUNNER_FLUTTER_WINDOW_H_

#include <flutter/dart_project.h>
#include <flutter/flutter_view_controller.h>
#include <flutter/method_channel.h>

#include <memory>
#include <string>

#include "win32_window.h"

// Identifies the WM_COPYDATA message that carries a path (UTF-8) from a second
// instance started by the Explorer context menu.
constexpr ULONG_PTR kScanPathMessage = 0x52415343;

// Hosts the Flutter view and hands paths picked in Explorer to Dart.
class FlutterWindow : public Win32Window {
 public:
  // Creates a new FlutterWindow hosting a Flutter view running |project|.
  // |scan_path| is the UTF-8 path given on the command line, or empty.
  FlutterWindow(const flutter::DartProject& project, std::string scan_path);
  virtual ~FlutterWindow();

 protected:
  // Win32Window:
  bool OnCreate() override;
  void OnDestroy() override;
  LRESULT MessageHandler(HWND window, UINT const message, WPARAM const wparam,
                         LPARAM const lparam) noexcept override;

 private:
  // The project to run.
  flutter::DartProject project_;

  // The Flutter instance hosted by this window.
  std::unique_ptr<flutter::FlutterViewController> flutter_controller_;

  // Dart takes the waiting path when the user is signed in and the home screen
  // is ready; until then it stays here.
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>> channel_;
  std::string scan_path_;
};

#endif  // RUNNER_FLUTTER_WINDOW_H_
