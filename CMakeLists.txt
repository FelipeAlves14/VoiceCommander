cmake_minimum_required(VERSION 3.28.0...3.28.0 FATAL_ERROR)

project(VoiceCommander)

#-----------------------------------------------------------------------------
# Extension meta-information
set(EXTENSION_HOMEPAGE "https://www.slicer.org/wiki/Documentation/Nightly/Extensions/VoiceCommander")
set(EXTENSION_CONTRIBUTORS "John Doe (AnyWare Corp.), Felipe Vasconcelos (IBBIC)")
set(EXTENSION_DESCRIPTION "Simple extension for executing simple commands by voice")
set(EXTENSION_ICONURL "https://www.example.com/Slicer/Extensions/VoiceCommander.png")
set(EXTENSION_SCREENSHOTURLS "https://www.example.com/Slicer/Extensions/VoiceCommander/Screenshots/1.png")
set(EXTENSION_DEPENDS "NA") # Specified as a list or "NA" if no dependencies

#-----------------------------------------------------------------------------
# Extension dependencies
find_package(Slicer REQUIRED)
include(${Slicer_USE_FILE})

#-----------------------------------------------------------------------------
# Extension modules
add_subdirectory(VoiceCommanderModule)
## NEXT_MODULE

#-----------------------------------------------------------------------------
include(${Slicer_EXTENSION_GENERATE_CONFIG})
include(${Slicer_EXTENSION_CPACK})
