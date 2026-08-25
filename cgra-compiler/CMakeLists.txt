cmake_minimum_required(VERSION 3.0.0)
set(PROJECT_NAME cgra-compiler)
project(${PROJECT_NAME} VERSION 0.1.0)

set(CMAKE_CXX_STANDARD 11)
set(CMAKE_BUILD_TYPE "Release")

file(GLOB_RECURSE CORE_SRCS ${CMAKE_SOURCE_DIR}/src/*.cpp)
list(REMOVE_ITEM CORE_SRCS ${CMAKE_SOURCE_DIR}/src/main.cpp)
add_library(fdra-compiler-core STATIC ${CORE_SRCS})
target_include_directories(fdra-compiler-core PUBLIC ${CMAKE_SOURCE_DIR}/include)

add_executable(${PROJECT_NAME} ${CMAKE_SOURCE_DIR}/src/main.cpp)
target_link_libraries(${PROJECT_NAME} fdra-compiler-core)

add_executable(fdra-native-packer ${CMAKE_SOURCE_DIR}/tools/fdra_native_packer.cpp)
target_link_libraries(fdra-native-packer fdra-compiler-core)

include(CTest)
if(BUILD_TESTING)
    add_executable(native-encoder-test ${CMAKE_SOURCE_DIR}/test/native_encoder_test.cpp)
    target_link_libraries(native-encoder-test fdra-compiler-core)
    add_test(NAME native-encoder-test COMMAND native-encoder-test)
endif()

