Stage a file where a browser's file upload can read it: outside the crew's clone and any synced folder.

    <crew> upload stage <file> <folder name>     copy the file to <cache>/<folder name>/ and print the copy's path
    <crew> upload clear <folder name>            delete that folder

<cache> is $XDG_CACHE_HOME/<crew>/upload, by default ~/.cache/<crew>/upload (crewkit.machine.spec.cache_dir). Chrome's file_upload can't read a cloud-synced folder such as Google Drive, so a crew stages there first.
