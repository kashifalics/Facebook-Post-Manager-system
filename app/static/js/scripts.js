document.addEventListener('DOMContentLoaded', function () {
  // Media file handling and preview (simplified)
  const mediaInput = document.getElementById('default_media');
  if (mediaInput) {
    mediaInput.addEventListener('change', function () {
      const file = this.files[0];
      if (!file) return;

      const maxFileSize = 16 * 1024 * 1024; // 16MB limit
      if (file.size > maxFileSize) {
        alert('File size exceeds 16MB limit.');
        this.value = ''; // Clear input
        return;
      }

      const fileType = file.type;
      if (!fileType.startsWith('image/') && !fileType.startsWith('video/')) {
        alert('Unsupported media type. Please upload image or video.');
        this.value = '';
      }
    });
  }

  // Select All Checkbox Logic
  var headerCheckbox = document.getElementById('select-all-header');
  var pageCheckboxes = document.querySelectorAll('.page-checkbox');

  if (headerCheckbox) {
    headerCheckbox.addEventListener('change', function() {
      pageCheckboxes.forEach(function(checkbox) {
        if (checkbox !== headerCheckbox) {
          checkbox.checked = headerCheckbox.checked;
        }
      });
    });

    pageCheckboxes.forEach(function(checkbox) {
      if (checkbox !== headerCheckbox) {
        checkbox.addEventListener('change', function() {
          var allChecked = Array.from(pageCheckboxes).filter(cb => cb !== headerCheckbox).every(cb => cb.checked);
          headerCheckbox.checked = allChecked;
          headerCheckbox.indeterminate = !allChecked && Array.from(pageCheckboxes).filter(cb => cb !== headerCheckbox).some(cb => cb.checked);
        });
      }
    });
  }

  // Form submission handling
  var form = document.querySelector('.schedule-form');
  if (form) {
    form.addEventListener('submit', function (e) {
      // Check if any pages are selected
      var selectedPages = document.querySelectorAll('input[name^="select_"]:checked');
      
      if (selectedPages.length === 0) {
        e.preventDefault();
        alert('⚠️ Please select at least one page to post to!');
        return false;
      }
      
      // Show loading state
      var submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn) {
        submitBtn.textContent = 'Posting...';
        submitBtn.disabled = true;
      }
    });
  }
});
