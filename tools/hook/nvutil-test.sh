#!/bin/sh
# Hook test. BB10's startup.sh (service carriermgr) runs /base/bin/nvutil if it exists, as
# root, with "-c read -f /tmp/mep.bin NV_OSSTORE_MepData_NUM". This stand-in only records
# that it ran and exits: it must stay fast and must not create /tmp/mep.bin.
echo "hooktest: ran at $(date) pid $$ args: $*" >> /accounts/devuser/hooktest.log
exit 1
